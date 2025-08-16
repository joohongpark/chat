import streamlit as st
import google.generativeai as genai
import json
from chromadb import PersistentClient
from sentence_transformers import SentenceTransformer
import torch

# 비밀번호 설정
ADMIN_PASSWORD = "change-me"
# API 키 설정
GEMINI_API_KEY = ""

# Streamlit 페이지 설정 (맨 처음에 호출해야 함)
st.set_page_config(
    page_title="한국어 학습자 문장 오류 피드백 챗봇",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Gemini API 설정
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('models/gemini-2.0-flash')

# ChromaDB 설정
chroma_client = PersistentClient(path="./korean_chromadb")
collection = chroma_client.get_collection("korean_all")

# embedding 모델 불러오기 (캐싱으로 재로딩 방지)
@st.cache_resource
def load_embedding_model():
    try:
        # CPU로 강제 로딩하여 meta tensor 문제 해결
        model = SentenceTransformer(
            "./model/KURE-v1",
            local_files_only=True,
            device='mps' if torch.backends.mps.is_available() else 'cpu'
        )
        return model
    except Exception as e:
        st.error(f"모델 로딩 실패: {str(e)}")
        st.error("모델 파일이 './model/KURE-v1' 경로에 있는지 확인해주세요.")
        st.stop()
        return None

embed_model = load_embedding_model()

# 프롬프트 생성 함수
def build_prompt(user_sentence, results, prompt_template, rag_template, corrections_template):
    # RAG 결과를 포맷 스트링으로 변환
    rag_results = ""
    for i, doc, meta in zip(range(1, len(results['documents'][0]) + 1),
                            results['documents'][0],
                            results['metadatas'][0]):
        
        # corrections 처리
        corrections_text = ""
        try:
            corrections = json.loads(meta['corrections'])
        except:
            corrections = []
        
        for c in corrections:
            correction_formatted = corrections_template.format(
                index=c.get('index', '?'),
                morph=c.get('morph', '?'),
                pos=c.get('pos', '?'),
                action=c.get('action', '?'),
                annotation=c.get('annotation', '?'),
            )
            corrections_text += correction_formatted + "\n"
        
        # 각 RAG 결과 포맷팅
        rag_result = rag_template.format(
            i=i,
            doc=doc,
            wrong_morphs=meta.get('wrong_morphs', ''),
            wrong_pos=meta.get('wrong_pos', ''),
            error_tags=meta.get('error_tags', ''),
            국적=meta.get('국적', ''),
            수집_대상=meta.get('수집 대상', ''),
            어절=meta.get('어절', ''),
            자료_유형=meta.get('자료 유형', ''),
            작문_유형=meta.get('작문 유형', ''),
            장르=meta.get('장르', ''),
            주제=meta.get('주제', ''),
            학습_환경=meta.get('학습 환경', ''),
            학습자_유형=meta.get('학습자 유형', ''),
            한국어_등급=meta.get('한국어 등급', ''),
            corrections=corrections_text
        )
        rag_results += rag_result + "\n"
    
    # 프롬프트 템플릿에 값 치환
    final_prompt = prompt_template.format(
        user_sentence=user_sentence,
        rag_results=rag_results
    )
    return final_prompt

# RAG 결과 미리보기 함수
def preview_rag_results(user_input, rag_template, corrections_template, n_results=3):
    # 1. 사용자 문장을 기존 임베딩 모델로 벡터화
    query_embedding = embed_model.encode(user_input).tolist()

    # 2. ChromaDB에서 유사 문장 검색
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=n_results
    )

    # 3. RAG 결과만 포맷팅 (프롬프트 템플릿 없이)
    rag_results = ""
    for i, doc, meta in zip(range(1, len(results['documents'][0]) + 1),
                            results['documents'][0],
                            results['metadatas'][0]):
        
        # corrections 처리
        corrections_text = ""
        try:
            corrections = json.loads(meta['corrections'])
        except:
            corrections = []
        
        for c in corrections:
            correction_formatted = corrections_template.format(
                index=c.get('index', '?'),
                morph=c.get('morph', '?'),
                pos=c.get('pos', '?'),
                action=c.get('action', '?'),
                annotation=c.get('annotation', '?'),
            )
            corrections_text += correction_formatted + "\n"
        
        # 각 RAG 결과 포맷팅
        rag_result = rag_template.format(
            i=i,
            doc=doc,
            wrong_morphs=meta.get('wrong_morphs', ''),
            wrong_pos=meta.get('wrong_pos', ''),
            error_tags=meta.get('error_tags', ''),
            국적=meta.get('국적', ''),
            수집_대상=meta.get('수집 대상', ''),
            어절=meta.get('어절', ''),
            자료_유형=meta.get('자료 유형', ''),
            작문_유형=meta.get('작문 유형', ''),
            장르=meta.get('장르', ''),
            주제=meta.get('주제', ''),
            학습_환경=meta.get('학습 환경', ''),
            학습자_유형=meta.get('학습자 유형', ''),
            한국어_등급=meta.get('한국어 등급', ''),
            corrections=corrections_text
        )
        rag_results += rag_result + "\n"
    
    return rag_results

# 전체 파이프라인 함수
def chatbot_feedback(user_input, prompt_template, rag_template, corrections_template, n_results=3):
    # 1. 사용자 문장을 기존 임베딩 모델로 벡터화
    query_embedding = embed_model.encode(user_input).tolist()

    # 2. ChromaDB에서 유사 문장 검색
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=n_results
    )

    # 3. 프롬프트 생성
    prompt = build_prompt(user_input, results, prompt_template, rag_template, corrections_template)

    print(prompt)

    # 4. LLM 응답 생성
    response = model.generate_content(prompt)
    return response.text, prompt

# 기본 프롬프트 템플릿
# 포매팅 변수 설명:
# - {user_sentence}: 사용자가 입력한 한국어 학습자 문장
# - {rag_results}: ChromaDB에서 검색된 유사 예시 문장들과 오류 정보
DEFAULT_PROMPT_TEMPLATE = """학습자 문장: {user_sentence}

## RAG 검색 결과
{rag_results}


# 분석 지침
## 목표
학습자가 입력한 한국어 문장을 분석하여 오류를 찾아내고, 올바른 표현으로 교정하는 것입니다.

## 단계 1: 문장 상태 판별
먼저 예시 문장들을 분석하세요:
- "오류 태그"가 비어있는 예시 = 올바른 문장
- "오류 태그"가 있는 예시 = 틀린 문장

학습자 문장과 올바른 예시가 유사하면 → 칭찬 모드
학습자 문장과 틀린 예시가 유사하면 → 교정 모드

## 단계 2: 답변 형식 (반드시 준수)

### 올바른 경우:
```
✅ 좋아요! 이 문장은 맞아요.
💫 이렇게도 할 수 있어요: [다른 표현 1개]
```

### 틀린 경우:
```
🔍 **문제**: [15단어 이하로 핵심만]
✏️ **고치기**: 
   - 원래: [틀린 부분]  
   - 고친: [올바른 표현]
💡 **기억**: [핵심 포인트 1개, 15단어 이하]
```

## 단계 3: 언어 규칙
- 문법 용어 금지: "조사"→"토씨", "서술어"→"동작말" 
- 한 문장 15단어 이하
- 한자어보다 쉬운 말 사용
- 전체 50단어 넘지 말기

## 단계 4: 예시 활용
- 같은 국적 학습자 예시가 있으면 → "○○○ 사람들이 자주 하는 실수예요"
- 올바른 예시가 있으면 → "이 표현도 좋아요: [예시]"
- 비슷한 등급 예시가 있으면 → "○급에서 많이 틀려요"

---

**중요**: 복잡한 문법 설명 금지. 학습자가 바로 써먹을 수 있는 실용적 조언만 제공하세요.
"""

# 기본 RAG 결과 템플릿
# 포매팅 변수 설명:
# - {i}: 예시 번호 (1, 2, 3...)
# - {doc}: 검색된 예시 문장 내용
# - {wrong_morphs}: 오류가 있는 형태소들
# - {wrong_pos}: 오류가 있는 품사들
# - {error_tags}: 오류 유형 태그들
# - {국적}: 학습자의 국적 정보
# - {한국어_등급}: 학습자의 한국어 숙련도 등급
# - {corrections}: 구체적인 오류 수정 정보들 (하위 템플릿으로 생성됨)
DEFAULT_RAG_TEMPLATE = """[예시 {i}]
문장: {doc}
문장 형태소: {wrong_morphs}
문장 품사: {wrong_pos}
오류 태그: {error_tags}
국적: {국적}
한국어 등급: {한국어_등급}
{corrections}
"""

# 기본 corrections 템플릿
# 포매팅 변수 설명:
# - {morph}: 오류가 발견된 형태소 (단어나 어미 등)
# - {pos}: 해당 형태소의 품사 정보
# - {action}: 수정 방법이나 오류 유형 (추가, 삭제, 변경 등)
# - {annotation}: 오류에 대한 상세한 설명이나 주석
DEFAULT_CORRECTIONS_TEMPLATE = " - 오류 형태소: '{morph}' ({pos}) / 오류 유형: {action} / 주석: {annotation}"


# 로그인 체크 함수
def check_password():
    """비밀번호 인증을 위한 함수"""
    def password_entered():
        if st.session_state["password"] == ADMIN_PASSWORD:
            st.session_state["authenticated"] = True
            del st.session_state["password"]  # 보안을 위해 비밀번호 삭제
        else:
            st.session_state["authenticated"] = False

    # 인증된 상태가 아니면 로그인 화면 표시
    if "authenticated" not in st.session_state or not st.session_state["authenticated"]:
        st.title("🔒 한국어 학습자 문장 오류 피드백 챗봇")
        st.markdown("---")
        st.markdown("### 접근 권한 인증")
        st.text_input(
            "비밀번호를 입력하세요",
            type="password",
            on_change=password_entered,
            key="password",
            placeholder="비밀번호 입력"
        )
        
        if "authenticated" in st.session_state and not st.session_state["authenticated"]:
            st.error("❌ 잘못된 비밀번호입니다.")

        st.stop()  # 인증되지 않으면 여기서 실행 중단
    
    return True

# 로그인 체크 실행
check_password()

# Streamlit UI (인증 후에만 실행됨)
st.title("한국어 학습자 문장 오류 피드백 챗봇")

# 로그아웃 버튼 추가
col_logout, col_space = st.columns([1, 10])
with col_logout:
    if st.button("🚪 로그아웃"):
        st.session_state["authenticated"] = False
        st.rerun()

# 전체 레이아웃을 좌우 2열로 분할 (넓은 화면에서는 더 넓게)
left_col, right_col = st.columns([1, 1])

with left_col:
    st.markdown("## 설정")
    
    # 사용자 입력 및 설정
    user_input = st.text_area(
        "학습자가 입력할 문장",
        placeholder="한국어 문장을 입력해 보세요.\n예: '저는 한국어를 배우고 있습니다.'",
        height=100
    )
    
    n_results = st.slider(
        "RAG 검색결과 개수",
        min_value=1,
        max_value=10,
        value=3,
        step=1
    )
    
    st.markdown("### 프롬프트 템플릿")
    st.markdown("""
    **사용 가능한 포매팅 변수:**
    - `{user_sentence}`: 사용자가 입력한 한국어 학습자 문장
    - `{rag_results}`: ChromaDB에서 검색된 유사 예시 문장들과 오류 정보
    """)
    prompt_template = st.text_area(
        "메인 프롬프트 템플릿",
        value=DEFAULT_PROMPT_TEMPLATE,
        height=150,
        placeholder="프롬프트 템플릿을 입력하세요.\n사용 가능한 변수: {user_sentence}(입력문장), {rag_results}(검색결과)"
    )
    
    st.markdown("### RAG 결과 템플릿")
    st.markdown("""
    **사용 가능한 포매팅 변수:**
    - `{i}`: 예시 번호 (1, 2, 3...)
    - `{doc}`: 검색된 예시 문장 내용
    - `{wrong_morphs}`: 오류가 있는 형태소들
    - `{wrong_pos}`: 오류가 있는 품사들
    - `{error_tags}`: 오류 유형 태그들
    - `{국적}`: 학습자의 국적 정보
    - `{한국어_등급}`: 학습자의 한국어 숙련도 등급
    - `{corrections}`: 구체적인 오류 수정 정보들 (하위 템플릿으로 생성됨)
    """)
    rag_template = st.text_area(
        "RAG 결과 반복 템플릿",
        value=DEFAULT_RAG_TEMPLATE,
        height=100,
        placeholder="각 검색 결과에 대해 반복될 템플릿입니다.\n사용 가능한 변수: {i}(번호), {doc}(문장), {error_tags}(오류태그), {corrections}(수정정보) 등"
    )
    
    st.markdown("### Corrections 템플릿")
    st.markdown("""
    **사용 가능한 포매팅 변수:**
    - `{morph}`: 오류가 발견된 형태소 (단어나 어미 등)
    - `{pos}`: 해당 형태소의 품사 정보
    - `{action}`: 수정 방법이나 오류 유형 (추가, 삭제, 변경 등)
    - `{annotation}`: 오류에 대한 상세한 설명이나 주석
    """)
    corrections_template = st.text_area(
        "Corrections 형태소 템플릿",
        value=DEFAULT_CORRECTIONS_TEMPLATE,
        height=50,
        placeholder="각 correction에 대해 반복될 템플릿입니다.\n사용 가능한 변수: {morph}(형태소), {pos}(품사), {action}(오류유형), {annotation}(주석)"
    )
    
    # 버튼 영역을 두 개 열로 분할
    col1, col2 = st.columns(2)
    
    with col1:
        # RAG 미리보기 버튼
        if st.button("RAG 미리보기", use_container_width=True):
            if user_input.strip():
                with st.spinner("RAG 결과 검색 중..."):
                    rag_preview = preview_rag_results(
                        user_input, rag_template, corrections_template, n_results
                    )
                    
                    # RAG 미리보기 결과를 세션 상태에 저장
                    st.session_state.rag_preview = rag_preview
                    st.success("RAG 결과를 불러왔습니다!")
            else:
                st.error("학습자 문장을 입력해주세요.")
    
    with col2:
        # 분석 버튼
        if st.button("분석하기", type="primary", use_container_width=True):
            if user_input.strip():
                with st.spinner("분석 중..."):
                    llm_result, raw_prompt = chatbot_feedback(
                        user_input, prompt_template, rag_template, corrections_template, n_results
                    )
                    
                    # 결과를 세션 상태에 저장
                    st.session_state.llm_result = llm_result
                    st.session_state.raw_prompt = raw_prompt
                    st.success("분석이 완료되었습니다!")
            else:
                st.error("학습자 문장을 입력해주세요.")

with right_col:
    st.markdown("## 분석 결과")
    
    # RAG 미리보기 결과 표시
    if 'rag_preview' in st.session_state:
        st.markdown("### RAG 검색 결과")
        st.text_area(
            "RAG 미리보기",
            value=st.session_state.rag_preview,
            height=200,
            disabled=True,
            label_visibility="collapsed"
        )
    
    # LLM 분석 결과 표시
    if 'llm_result' in st.session_state and 'raw_prompt' in st.session_state:
        st.markdown("### LLM 응답")
        st.text_area(
            "피드백 결과",
            value=st.session_state.llm_result,
            height=250,
            disabled=True,
            label_visibility="collapsed"
        )
        
        st.markdown("### 사용된 프롬프트")
        st.text_area(
            "Raw 프롬프트",
            value=st.session_state.raw_prompt,
            height=250,
            disabled=True,
            label_visibility="collapsed"
        )
    elif 'rag_preview' not in st.session_state:
        st.info("좌측에서 'RAG 미리보기' 또는 '분석하기'를 클릭하면 결과가 여기에 표시됩니다.")