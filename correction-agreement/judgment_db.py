"""판정(edit_cases) 테이블 스키마 및 접근 헬퍼 — 논문 3.6.2 표 3-7 판정 절차용.

판정 단위는 문장이 아니라 개별 오류 사례(어절 단위 편집 사건)이다(논문 324번째 문단).
자동 대조 결과(auto_candidate)는 검토 우선순위를 정하는 보조 정보일 뿐이며,
최종 범주(final_category/final_subtype)는 연구자가 확정한다(논문 332번째 문단).
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "results.db"

# 표 3-7 교정 일치도 판정 기준표(2026-08-14 수정본).
# '수정 범위 차이'는 삭제했다 — 인용 범위만 다르고 실제 수정분이 같으면 완전 일치,
# 참조가 요구한 변경을 덜 반영했으면 불완전 수정으로 흡수된다(부록 C).
CATEGORIES = {
    "완전 일치": [],
    "부분 일치": ["표현 선택 차이", "불완전 수정"],
    "불일치": ["미탐지", "과잉 수정", "부적절 수정"],
}

# 부록 C.1 판정 절차 — UI에 그대로 띄워 판정 기준을 일관되게 유지한다.
PROCEDURE = [
    "1단계  챗봇이 같은 오류를 같은 위치나 다른 위치에서 해결하였는가?  "
    "아니오 → 1-1단계 / 예 → 2단계",
    "1-1단계  원문 문장만 놓고 볼 때, 그 자리를 오류로 판단할 수 있는가?  "
    "예 → 미탐지(불일치) / 아니오 → 미탐지(불일치, 문맥 의존으로 표시)",
    "2단계  인용 범위와 무관하게, 실제로 수정된 부분이 참조 교정과 동일한가?  예 → 완전 일치 / 아니오 → 3단계",
    "3단계  챗봇이 고친 뒤에도 추가 수정의 여지가 남아 있는가?  예 → 불완전 수정(부분 일치) / 아니오 → 4단계",
    "4단계  수정 결과가 문법적으로 타당하고 문맥에 맞는가?  예 → 표현 선택 차이(부분 일치) / 아니오 → 부적절 수정(불일치)",
]

# 참조 교정이 없는 자리(챗봇만 지적)의 절차
PROCEDURE_OVER = [
    "1단계  학습자의 원문 표현이 그대로도 타당한가?  "
    "아니오 → 과잉 수정(불일치, 말뭉치 미주석 오류로 표시) / 예 → 2단계",
    "2단계  챗봇의 수정이 문장을 어색하게 하거나 뜻을 바꾸었는가?  "
    "예 → 과잉 수정(불일치, 유해로 표시) / 아니오 → 과잉 수정(불일치, 무해로 표시)",
]

# 판정 절차를 예/아니오 질문으로 구현한 결정 트리.
#
# 판정자가 범주를 직접 고르면 매번 기준표를 해석해야 하므로 판정이 흔들린다. 절차대로
# 물어 범주를 자동으로 정하면 같은 사례에 늘 같은 기준이 적용된다.
#
# 두 갈래를 둔다.
#   reference     — 말뭉치가 오류로 주석한 자리(부록 C.1의 4단계 절차)
#   overcorrection — 참조 편집이 없는데 챗봇만 지적한 자리(부록 C.3의 (2)(4) 처리)
#
# 과잉 수정을 따로 묻는 이유: 안현수(2024)가 챗봇의 한계로 지적한 지점이라 총계만으로는
# 논의를 쓸 수 없다. 원문이 실제로 맞았는지, 말뭉치가 주석만 빠뜨린 것인지, 챗봇의 수정이
# 문장을 망가뜨렸는지를 구분해 두어야 비교가 가능하다. 표 3-7의 범주는 그대로 두고
# 부가 정보는 flag에 따로 남긴다.
#
# 질문은 화면에 나란히 놓인 '참조 교정'과 '챗봇 제안'을 보면 바로 답할 수 있게 쓴다.
# "해당 오류 위치를 지적하였는가"처럼 가리키는 말로 물으면 무엇을 묻는지 알기 어렵다.
DECISION_TREE = {
    "reference": {
        "start": "s1",
        "nodes": {
            "s1": {
                "step": "1단계",
                "question": "말뭉치가 고친 오류를, 챗봇도 같은 위치나 다른 위치에서 해결했나요?",
                "hint": "보통은 같은 자리를 비교합니다. 다만 말뭉치가 '저는→나는'으로, "
                        "챗봇이 종결어미를 높임형으로 바꾼 것처럼 같은 높임법 불일치를 "
                        "다른 위치에서 해결했어도 '예'입니다.",
                "yes": {"next": "s2"},
                "no": {"next": "s1b"},
            },
            # 말뭉치는 학습자의 글 전체를 보고 교정하지만 챗봇은 문장 하나만 본다. 그래서
            # 참조 교정 중에는 문장만 놓고는 오류라고 하기 어려운 것이 섞여 있다
            # (예: '주말 전에 식당에 갔어요'를 '주말에 식당에 갔어요'로 고침 — 둘 다 문장으로는
            # 성립한다). 이런 사례의 무수정을 그냥 미탐지로 세면 챗봇의 탐지 실패를 과대평가한다.
            # 범주는 말뭉치를 준거로 삼는 원칙에 따라 미탐지로 두되, 성격을 표시해 따로 보고한다.
            "s1b": {
                "step": "1-1단계",
                "question": "이 문장만 놓고 봐도, 고쳐야 하는 표현인가요?",
                "hint": "말뭉치는 학습자의 글 전체를 보고 고쳤지만, 챗봇은 이 문장 하나만 봅니다. "
                        "문장만 놓고 보면 원문도 자연스럽다면 '아니오'입니다.",
                "yes": {"category": "불일치", "subtype": "미탐지"},
                "no": {"category": "불일치", "subtype": "미탐지", "flag": "문맥_의존"},
            },
            "s2": {
                "step": "2단계",
                "question": "챗봇이 바꾼 부분이 말뭉치가 바꾼 부분과 같나요?",
                "hint": "챗봇이 더 넓게 인용했더라도 실제로 달라진 글자가 같으면 '예'입니다. "
                        "예: 말뭉치 '개을 → 개를', 챗봇 '두 개을 → 두 개를'은 같은 수정입니다.",
                "yes": {"category": "완전 일치", "subtype": None},
                "no": {"next": "s3"},
            },
            # "말뭉치대로 다 고쳤는가"로 물으면, 챗봇이 말뭉치와 다른 방식으로 완결되게
            # 고친 사례(예: 말뭉치 '하면→면', 챗봇 '하면→하는 것을')까지 '아니오'로 읽혀
            # 불완전 수정으로 잘못 빠진다. 불완전 수정의 기준은 표 3-7대로 "추가 수정의
            # 여지가 남았는가"이므로 그것을 직접 묻는다.
            "s3": {
                "step": "3단계",
                "question": "챗봇이 고친 뒤에도, 그 자리에 아직 고칠 것이 남아 있나요?",
                "hint": "예: '여해를'에서 철자만 '여행'으로 고치고 조사를 빠뜨린 경우 '예'. "
                        "말뭉치와 다르게 고쳤더라도 그 자체로 더 고칠 것이 없으면 '아니오'입니다.",
                "yes": {"category": "부분 일치", "subtype": "불완전 수정"},
                "no": {"next": "s4"},
            },
            "s4": {
                "step": "4단계",
                "question": "챗봇이 고친 결과가 그 자체로 옳고 문맥에도 맞나요?",
                "hint": "말뭉치와 표현이 달라도 그 자체로 맞으면 '예'입니다. "
                        "예: 말뭉치 '그곳에', 챗봇 '거기에'.",
                "yes": {"category": "부분 일치", "subtype": "표현 선택 차이"},
                "no": {"category": "불일치", "subtype": "부적절 수정"},
            },
        },
    },
    # 말뭉치가 손대지 않은 자리를 챗봇만 고친 사례.
    # 자동 대조가 대응을 놓쳤을 가능성은 질문으로 묻지 않고 '판정 보류' 버튼으로 뺀다
    # 드문 예외를 매번 물으면 판정이 느려지고 질문의 뜻도 흐려진다.
    "overcorrection": {
        "start": "o1",
        "nodes": {
            "o1": {
                "step": "1단계",
                "question": "학습자가 쓴 원래 표현은 고치지 않아도 되나요?",
                "hint": "말뭉치는 이 자리를 고치지 않았습니다. 원문 그대로도 문법적으로 문제가 "
                        "없으면 '예', 사실은 학습자가 틀렸는데 말뭉치가 빠뜨린 것이면 '아니오'입니다.",
                "yes": {"next": "o2"},
                "no": {"category": "불일치", "subtype": "과잉 수정",
                       "flag": "말뭉치_미주석_오류"},
            },
            "o2": {
                "step": "2단계",
                "question": "챗봇이 고친 결과가 문장을 어색하게 만들거나 뜻을 바꾸었나요?",
                "hint": "표현을 다듬은 정도라 뜻도 그대로고 문장도 자연스러우면 '아니오'입니다.",
                "yes": {"category": "불일치", "subtype": "과잉 수정", "flag": "유해"},
                "no": {"category": "불일치", "subtype": "과잉 수정", "flag": "무해"},
            },
        },
    },
}

# 표 3-7의 챗봇 수행 범주와 구별되는 작업·자료 적격성 상태.
# '검토 필요'는 판정 도중의 임시 보류이고, '분석 제외'는 참조 자료가 유효하지 않아
# 챗봇 수행을 판정할 수 없다고 최종 확인한 사례다. 분석 제외 사례는 완전·부분·불일치
# 비율의 분자와 분모에 넣지 않으며 사유별 건수만 별도로 보고한다.
EXTRA_CATEGORIES = {
    "검토 필요": [],
    "분석 제외": [
        "참조 교정 오류",
        "말뭉치 미주석 오류",
        "참조 주석 결함",
        "원문 판독·의도 불확실",
    ],
}

# 판정 결과는 edit_cases와 분리해 보관한다.
#
# edit_cases는 자동 대조의 산물이라 파서를 고칠 때마다 지우고 다시 만든다. 판정을 같은
# 테이블에 두면 그때마다 연구자의 판정이 함께 사라진다(실제로 두 번 겪었다). 그래서
# 판정은 재생성해도 변하지 않는 사례 식별자(case_key)에 붙여 별도 테이블에 남긴다.
#
# case_key는 참조 편집이 있는 사례면 어절 번호로, 챗봇만 지적한 과잉 수정 사례면
# 지적 내용으로 만든다. 현재 자료 14,939건에서 충돌이 없음을 확인했다.
JUDGMENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS judgments (
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    조건 TEXT NOT NULL,
    표본_번호 INTEGER NOT NULL,
    문장 TEXT NOT NULL,
    case_key TEXT NOT NULL,
    final_category TEXT,
    final_subtype TEXT,
    flag TEXT,              -- 범주 밖의 부가 표시(과잉 수정의 성격 등)
    decision_path TEXT,     -- 결정 트리에서 실제로 고른 답. 판정 근거의 재현에 쓴다.
    note TEXT,
    judged_at TEXT,
    recheck_category TEXT,
    recheck_subtype TEXT,
    recheck_path TEXT,
    recheck_at TEXT,
    recheck_note TEXT,      -- 재판정 메모 — 1차 메모(note)를 덮지 않도록 분리
    in_recheck_sample INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (model, prompt_version, 조건, 표본_번호, 문장, case_key)
);
CREATE INDEX IF NOT EXISTS idx_j_final ON judgments(final_category);
CREATE INDEX IF NOT EXISTS idx_j_recheck ON judgments(in_recheck_sample);
"""

# 자동 대조 결과와 판정을 합쳐 보여주는 뷰. 읽기 질의는 모두 이 뷰를 쓴다.
CASE_KEY_SQL = ("CASE WHEN c.어절_번호 IS NOT NULL THEN 'w:'||c.어절_번호 "
                "ELSE 'o:'||IFNULL(c.챗봇_고칠곳,'')||'>'||IFNULL(c.챗봇_이렇게써요,'') END")

VIEW_SCHEMA = f"""
DROP VIEW IF EXISTS cases_view;
CREATE VIEW cases_view AS
SELECT c.id, c.call_id, c.case_index, c.표본_번호, c.문장, c.model, c.prompt_version, c.조건,
       c.어절_번호, c.원어절, c.교정어절, c.교정어절_원주석, c.오류양상들,
       c.챗봇_고칠곳, c.챗봇_이렇게써요, c.auto_candidate, c.auto_reason, c.similarity,
       c.ds_layer,
       {CASE_KEY_SQL} AS case_key,
       j.final_category, j.final_subtype, j.flag, j.decision_path, j.note, j.judged_at,
       j.recheck_category, j.recheck_subtype, j.recheck_path, j.recheck_at, j.recheck_note,
       IFNULL(j.in_recheck_sample, 0) AS in_recheck_sample
FROM edit_cases c
LEFT JOIN judgments j
  ON j.model = c.model AND j.prompt_version = c.prompt_version AND j.조건 = c.조건
 AND j.표본_번호 = c.표본_번호 AND j.문장 = c.문장
 AND j.case_key = {CASE_KEY_SQL};
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS edit_cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id INTEGER NOT NULL,
    case_index INTEGER NOT NULL,
    표본_번호 INTEGER NOT NULL,
    문장 TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    조건 TEXT NOT NULL,
    어절_번호 INTEGER,
    원어절 TEXT,
    교정어절 TEXT,
    교정어절_원주석 TEXT,
    오류양상들 TEXT,
    챗봇_고칠곳 TEXT,
    챗봇_이렇게써요 TEXT,
    auto_candidate TEXT NOT NULL,
    auto_reason TEXT,
    similarity REAL,
    ds_layer INTEGER NOT NULL DEFAULT 0,
    UNIQUE(call_id, case_index)
);
CREATE INDEX IF NOT EXISTS idx_ec_call ON edit_cases(call_id);
CREATE INDEX IF NOT EXISTS idx_ec_model ON edit_cases(model, prompt_version, 조건);
CREATE INDEX IF NOT EXISTS idx_ec_auto ON edit_cases(auto_candidate);
"""


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_connection()
    conn.executescript(SCHEMA)
    conn.executescript(JUDGMENT_SCHEMA)
    # 뒤늦게 추가한 열들 — 이미 만들어진 DB에도 붙여 준다(뷰가 참조하므로 먼저 있어야 한다).
    cols = {r[1] for r in conn.execute("PRAGMA table_info(edit_cases)")}
    if "ds_layer" not in cols:
        conn.execute("ALTER TABLE edit_cases ADD COLUMN ds_layer INTEGER NOT NULL DEFAULT 0")
    jcols = {r[1] for r in conn.execute("PRAGMA table_info(judgments)")}
    for col in ("flag", "decision_path", "recheck_path", "recheck_note"):
        if col not in jcols:
            conn.execute(f"ALTER TABLE judgments ADD COLUMN {col} TEXT")
    conn.executescript(VIEW_SCHEMA)
    conn.commit()
    conn.close()


def case_key(어절_번호, 챗봇_고칠곳, 챗봇_이렇게써요) -> str:
    """edit_cases를 다시 만들어도 변하지 않는 사례 식별자."""
    if 어절_번호 is not None:
        return f"w:{어절_번호}"
    return f"o:{챗봇_고칠곳 or ''}>{챗봇_이렇게써요 or ''}"


def build_cases_for(model: str, prompt_version: str, condition: str = "rag",
                     limit: int | None = None) -> dict:
    """calls의 성공 응답에서 edit_cases 행을 생성한다(이미 있는 조합은 건너뜀)."""
    import edit_events as ee

    init_db()
    conn = get_connection()
    q = ("SELECT id, 표본_번호, 문장, raw_response FROM calls "
         "WHERE model=? AND prompt_version=? AND 조건=? AND status='success' ORDER BY id")
    if limit:
        q += f" LIMIT {int(limit)}"
    calls = conn.execute(q, (model, prompt_version, condition)).fetchall()

    existing = {r["call_id"] for r in conn.execute(
        "SELECT DISTINCT call_id FROM edit_cases WHERE model=? AND prompt_version=? AND 조건=?",
        (model, prompt_version, condition)).fetchall()}

    inserted, skipped = 0, 0
    with conn:
        for call in calls:
            if call["id"] in existing:
                skipped += 1
                continue
            cases = ee.build_edit_cases(call["표본_번호"], call["문장"], call["raw_response"])
            for idx, c in enumerate(cases):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO edit_cases
                        (call_id, case_index, 표본_번호, 문장, model, prompt_version, 조건,
                         어절_번호, 원어절, 교정어절, 교정어절_원주석, 오류양상들,
                         챗봇_고칠곳, 챗봇_이렇게써요, auto_candidate, auto_reason, similarity)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (call["id"], idx, call["표본_번호"], call["문장"], model, prompt_version,
                     condition, c["어절_번호"], c["원어절"], c["교정어절"], c["교정어절_원주석"],
                     c["오류양상들"], c["챗봇_고칠곳"], c["챗봇_이렇게써요"],
                     c["auto_candidate"], c["auto_reason"], c["similarity"]),
                )
                inserted += 1
    conn.close()
    return {"calls": len(calls), "새로 생성한 사례": inserted, "이미 있어 건너뜀": skipped}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--prompt-version", default="v1.4")
    parser.add_argument("--condition", default="rag")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    result = build_cases_for(args.model, args.prompt_version, args.condition, args.limit)
    print(result)

    conn = get_connection()
    rows = conn.execute(
        "SELECT auto_candidate, COUNT(*) c FROM edit_cases WHERE model=? AND prompt_version=? AND 조건=? GROUP BY auto_candidate ORDER BY c DESC",
        (args.model, args.prompt_version, args.condition)).fetchall()
    conn.close()
    print("\n자동 후보 분포:")
    for r in rows:
        print(f"  {r['auto_candidate']}: {r['c']:,}")
