"""교정 일치도 배치 실행 모니터링 대시보드 — 모델별 탭, 챗봇(RAG) vs 범용 조건 비교 중심.

results.db를 읽기 전용으로 폴링한다 — 쓰기는 run_batch.py만 담당.
standalone(같은 프롬프트에서 RAG만 뺀 조건) 비교는 더 이상 주 비교 대상이 아니라 화면에서 뺐다
(연구 질문이 "우리 챗봇(프롬프트+RAG) vs 범용 LLM"으로 바뀌었기 때문).

실행:
    streamlit run dashboard.py
"""
import sqlite3
import time
from pathlib import Path

import pandas as pd
import streamlit as st

DB_PATH = Path(__file__).resolve().parent / "results.db"
PRICE_TABLE = {
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemma-4-31b-it": (0.0, 0.0),
}
GENERIC_PROMPT_VERSION = "generic"

PROMPT_CHANGELOG = {
    "v1.4": "기존 프로덕션 프롬프트(변경 없음).",
    "v1.5": (
        "**v1.4 대비 변경점**: RAG 예시에 나타난 오류 패턴을 모델이 참고만 하고 자기 문장에 실제로 "
        "적용하지 않는 사례가 관찰되어, `[유사 사례 활용 규칙]`과 `[출력 안정성 규칙]` 체크리스트에 "
        "\"유사 사례에 나타난 패턴이 현재 문장에도 나타나는지 대조 확인하라\"는 지시를 추가했다."
    ),
    GENERIC_PROMPT_VERSION: (
        "**범용 조건**: 시스템 프롬프트 없이, 사용자 메시지 하나로만 구성. TOPIK 1급 맞춤 설계(최대 2개 "
        "오류, 문법 용어 금지, 4단계 고정 포맷, 예시 문체 규칙 등)를 전부 배제하고, "
        "\"다음 한국어 문장에서 틀리거나 어색한 부분이 있으면 고쳐 주세요. 어떤 부분을 어떻게 고쳤는지도 "
        "간단히 알려주세요\"라는 최소 지시만 준다. RAG 예시도 사용하지 않는다. decoding 파라미터도 "
        "지정하지 않아 Gemini 기본값(temperature=1.0)이 적용된다. "
        "실제 사용자가 시스템 프롬프트 없이 챗봇에 문장을 붙여넣는 상황을 재현하기 위한 조건이다."
    ),
}


def price_for(model: str) -> tuple[float, float]:
    return PRICE_TABLE.get(model, (0.30, 2.50))


st.set_page_config(page_title="교정 일치도 배치 모니터링", layout="wide")


@st.cache_data(ttl=5)
def load_df() -> pd.DataFrame:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    df = pd.read_sql_query("SELECT * FROM calls", conn)
    conn.close()
    return df


def compute_cost(df: pd.DataFrame) -> float:
    total = 0.0
    for model, g in df.groupby("model"):
        price_in, price_out = price_for(model)
        total += (
            (g["prompt_tokens"].fillna(0) * price_in
             + (g["candidates_tokens"].fillna(0) + g["thinking_tokens"].fillna(0)) * price_out)
            / 1_000_000
        ).sum()
    return total


def render_model_tab(df: pd.DataFrame, model: str):
    mdf = df[df["model"] == model]

    chatbot_versions = sorted(
        v for v in mdf.loc[mdf["조건"] == "rag", "prompt_version"].unique() if v != GENERIC_PROMPT_VERSION
    )
    if not chatbot_versions:
        st.warning("이 모델에 챗봇(rag) 결과가 없습니다.")
        return

    chatbot_version = st.selectbox(
        "챗봇 프롬프트 버전 (범용 조건과 비교할 대상)", chatbot_versions,
        index=len(chatbot_versions) - 1, key=f"cv_{model}",
    )

    with st.expander(f"챗봇 프롬프트 {chatbot_version} 변경 이력", expanded=(chatbot_version != "v1.4")):
        st.markdown(PROMPT_CHANGELOG.get(chatbot_version, "(기록 없음)"))
    with st.expander("범용 조건이란?", expanded=False):
        st.markdown(PROMPT_CHANGELOG[GENERIC_PROMPT_VERSION])

    chatbot_df = mdf[(mdf["조건"] == "rag") & (mdf["prompt_version"] == chatbot_version)]
    generic_df = mdf[(mdf["조건"] == "standalone") & (mdf["prompt_version"] == GENERIC_PROMPT_VERSION)]
    view_df = pd.concat([chatbot_df, generic_df])

    total = len(view_df)
    success = (view_df["status"] == "success").sum()
    failed = (view_df["status"] == "failed").sum()
    pending = (view_df["status"] == "pending").sum()
    done = success + failed
    cost = compute_cost(view_df)

    st.progress(done / total if total else 0, text=f"{done:,} / {total:,} 처리 완료 ({done / total * 100:.1f}%)" if total else "대상 없음")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("성공", f"{success:,}")
    c2.metric("실패", f"{failed:,}")
    c3.metric("대기", f"{pending:,}")
    c4.metric("누적 예상 비용", f"${cost:.4f}")

    st.divider()
    st.subheader(f"문장별 응답 비교 — 챗봇({chatbot_version}, RAG) vs 범용 조건")

    chatbot_success = chatbot_df[chatbot_df["status"] == "success"]
    generic_success = generic_df[generic_df["status"] == "success"]
    sentence_keys = (
        pd.concat([chatbot_success[["표본_번호", "문장"]], generic_success[["표본_번호", "문장"]]])
        .drop_duplicates().sort_values("표본_번호")
    )

    tab_key = f"{model}_{chatbot_version}"
    show_only_pairs = st.checkbox("두 조건 모두 완료된 문장만 보기", value=True, key=f"pairs_{tab_key}")
    grade_options = sorted(view_df["한국어_등급"].dropna().unique().tolist())
    grade_filter = st.multiselect("등급 필터", options=grade_options, default=[], key=f"grade_{tab_key}")

    for _, key_row in sentence_keys.iterrows():
        sample_id, sentence = key_row["표본_번호"], key_row["문장"]
        chat_row = chatbot_success[(chatbot_success["표본_번호"] == sample_id) & (chatbot_success["문장"] == sentence)]
        gen_row = generic_success[(generic_success["표본_번호"] == sample_id) & (generic_success["문장"] == sentence)]

        if show_only_pairs and (len(chat_row) == 0 or len(gen_row) == 0):
            continue

        ref = chat_row if len(chat_row) else gen_row
        if grade_filter:
            grade = ref["한국어_등급"].iloc[0] if len(ref) else None
            if grade not in grade_filter:
                continue

        grade = ref["한국어_등급"].iloc[0] if len(ref) else "?"
        err_n = ref["오류어절수"].iloc[0] if len(ref) else "?"
        st.markdown(
            f"**[{sample_id}] {sentence}**  <span style='color:gray'>(등급 {grade} / 오류어절 {err_n}개)</span>",
            unsafe_allow_html=True,
        )

        c1, c2 = st.columns(2)
        with c1:
            st.caption(f"챗봇 (조건=rag, 프롬프트 {chatbot_version})")
            if len(chat_row):
                st.text(chat_row.iloc[0]["raw_response"])
                examples = chat_row.iloc[0]["rag_examples"]
                with st.expander(f"RAG 검색 결과 보기{'' if examples else ' (검색된 사례 없음)'}"):
                    st.text(examples if examples else "(검색된 유사 사례 없음)")
            else:
                st.caption("(미완료)")
        with c2:
            st.caption("범용 조건 (시스템 프롬프트 없음, RAG 없음)")
            if len(gen_row):
                st.text(gen_row.iloc[0]["raw_response"])
            else:
                st.caption("(미완료)")
        st.divider()


st.title("교정 일치도 배치 모니터링")

if not DB_PATH.exists():
    st.error(f"{DB_PATH} 가 없습니다. db.py를 먼저 실행하세요.")
    st.stop()

df = load_df()

models = sorted(df["model"].dropna().unique().tolist())
if not models:
    st.warning("데이터 없음")
    st.stop()

# st.tabs는 화면에 안 보이는 탭까지 매번 렌더링해서 모델이 늘수록 느려진다.
# 라디오 버튼으로 바꿔서 선택한 모델 하나만 실제로 그린다.
selected_model = st.radio("모델", models, horizontal=True)
render_model_tab(df, selected_model)

st.divider()
auto = st.checkbox("자동 새로고침 (30초)", value=False)
if auto:
    time.sleep(30)
    st.rerun()
