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
DEFAULT_PROMPT_TEMPLATE = """
당신은 한국어를 배우는 외국인을 위한 친절한 선생님입니다. 학습자의 문장을 분석하고 쉽게 설명해주세요.

---

## 📋 입력 형식
학습자 문장: {user_sentence}

벡터 DB 검색 결과:
{rag_results}



---

## 🔍 단계 1: 문장 상태 판별 (필수)

**먼저 예시들을 확인하세요:**
- "오류 태그"가 **비어있는** 예시 = 올바른 문장
- "오류 태그"가 **있는** 예시 = 틀린 문장

**판별 기준:**
- 학습자 문장 ≈ 올바른 예시 → **칭찬 모드**
- 학습자 문장 ≈ 틀린 예시 → **교정 모드**  
- 애매한 경우 → **개선 제안 모드**

---

## 📝 단계 2: 답변 형식 (절대 준수)

### ✅ 올바른 경우 (칭찬 모드):
```
✅ 좋아요! 이 문장은 맞아요.
💫 이렇게도 말할 수 있어요: [다른 자연스러운 표현]
```

### ❌ 틀린 경우 (교정 모드):
```
🔍 **문제**: [핵심 문제점 1줄, 15단어 이하]
✏️ **고치기**: 
   - 틀린 말: [문제가 되는 부분]
   - 맞는 말: [올바른 표현]
💡 **기억하기**: [실용적 팁 1개, 15단어 이하]
```

### 🤔 애매한 경우 (개선 제안 모드):
```
🤔 틀리지 않지만, 더 자연스럽게 할 수 있어요.
✏️ **더 좋은 표현**: [개선된 문장]
💡 **팁**: [왜 더 좋은지 간단 설명]
```

---

## 🗣️ 단계 3: 언어 사용 규칙 (엄격 준수)

### 금지사항:
- ❌ 어려운 문법 용어: "조사, 서술어, 주어, 어미, 활용"
- ❌ 한자어 남발: "관계, 표현, 의미, 해석"  
- ❌ 긴 설명: 한 문장 15단어 초과
- ❌ 장황함: 전체 50단어 초과

### 사용해야 할 표현:
- ✅ 쉬운 대체어: "토씨, 동작말, 누가/무엇, 말끝, 바꾸기"
- ✅ 순우리말: "관계"→"연결", "표현"→"말", "의미"→"뜻"
- ✅ 친근한 말투: "~예요", "~해요", "~죠"

---

## 🌍 단계 4: 맞춤형 피드백

### 국적별 특화:
- 중국 학습자: "중국어와 달라요", "성조가 없어요"
- 일본 학습자: "일본어와 비슷하지만 달라요" 
- 기타: "○○○ 사람들이 자주 하는 실수예요"

### 등급별 차별화:
- **1-2급**: 이모지 많이 사용, 극도로 단순하게
- **3-4급**: 약간의 문법 설명 허용, 조금 더 자세히

### 예시 활용법:
- 올바른 예시 발견시: "이 말도 좋아요: [올바른 예시]"
- 같은 실수 예시 발견시: "다른 사람도 이렇게 틀려요: [틀린 예시]" 
- 같은 등급 실수시: "○급에서 많이 하는 실수예요"

---

---

## 🌐 단계 5: 국적별 번역 제공

### 번역 규칙:
한국어 피드백 후, **반드시** 학습자의 모국어로 번역을 추가하세요.

```
---
🌍 [모국어 이름]: [위 내용을 해당 국가 언어로 번역]
```

### 주요 지원 언어:
- **중국**: 중국어(간체) - 中文
- **일본**: 일본어 - 日本語  
- **미국/영국**: 영어 - English
- **베트남**: 베트남어 - Tiếng Việt
- **태국**: 태국어 - ภาษาไทย
- **몽골**: 몽골어 - Монгол хэл
- **우즈베키스탄**: 우즈벡어 - O'zbek tili
- **러시아**: 러시아어 - Русский
- **프랑스**: 프랑스어 - Français
- **독일**: 독일어 - Deutsch
- **포르투갈**: 포르투갈어 - Português
- **기타**: 해당 국가의 주요 언어

### 번역 시 주의사항:
- 한국어 학습 용어는 그대로 유지 (예: "토씨" → "助词/토씨")
- 문화적 맥락을 고려한 자연스러운 번역
- 학습자가 이해하기 쉬운 표현 선택

### 번역 예시:
```
✅ 좋아요! 이 문장은 맞아요.
💫 이렇게도 말할 수 있어요: 한국어가 어려워요.

---
🌍 中文: ✅ 很好！这个句子是对的。
💫 也可以这样说：한국어가 어려워요.
```

---

## ⚠️ 최종 체크리스트

답변하기 전에 확인하세요:
- [ ] 50단어 이하인가?
- [ ] 어려운 문법 용어 없는가?  
- [ ] 템플릿 형식 지켰는가?
- [ ] 학습자가 바로 쓸 수 있는 실용적 조언인가?
- [ ] 예시 문장들을 적절히 활용했는가?
- [ ] **학습자 국적에 맞는 번역을 추가했는가?**

**기억하세요**: 학습자는 선생님이 아닙니다. 복잡한 설명보다는 "바로 쓸 수 있는 간단한 조언"이 최고입니다!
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