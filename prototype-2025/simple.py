import streamlit as st
import google.generativeai as genai
import json
from chromadb import PersistentClient
from sentence_transformers import SentenceTransformer

# Gemini API 설정
genai.configure(api_key='')  # 여기에 실제 키 입력
model = genai.GenerativeModel('models/gemini-2.0-flash')

# ChromaDB 설정
chroma_client = PersistentClient(path="./korean_chromadb")
collection = chroma_client.get_collection("korean_all")

# embedding 모델 불러오기
embed_model = SentenceTransformer(
        "./model/KURE-v1",
        local_files_only=True,
)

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
DEFAULT_PROMPT_TEMPLATE = """학습자 문장: {user_sentence}

{rag_results}

위의 예시들을 참고하여, 학습자 문장의 오류를 분석하고 다음 항목을 포함하여 설명해 주세요:
1. 어떤 부분이 왜 틀렸는지
2. 어떻게 수정해야 하는지
3. 학습자 수준(초급/중급)에 맞게 쉽게 설명해 주세요.
"""

# 기본 RAG 결과 템플릿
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
DEFAULT_CORRECTIONS_TEMPLATE = " - 오류 형태소: '{morph}' ({pos}) / 오류 유형: {action} / 주석: {annotation}"

# Streamlit UI
st.title("한국어 학습자 문장 오류 피드백 챗봇")

# 전체 레이아웃을 좌우 2열로 분할
left_col, right_col = st.columns([1, 1])

with left_col:
    st.markdown("## 설정")
    
    # 사용자 입력 및 설정
    user_input = st.text_area(
        "학습자 문장",
        placeholder="한국어 문장을 입력해 보세요...",
        height=100
    )
    
    n_results = st.slider(
        "검색 결과 수",
        min_value=1,
        max_value=10,
        value=3,
        step=1
    )
    
    st.markdown("### 프롬프트 템플릿")
    prompt_template = st.text_area(
        "메인 프롬프트 템플릿",
        value=DEFAULT_PROMPT_TEMPLATE,
        height=150,
        placeholder="프롬프트 템플릿을 입력하세요. {user_sentence}와 {rag_results}를 사용할 수 있습니다."
    )
    
    st.markdown("### RAG 결과 템플릿")
    rag_template = st.text_area(
        "RAG 결과 반복 템플릿",
        value=DEFAULT_RAG_TEMPLATE,
        height=100,
        placeholder="각 검색 결과에 대해 반복될 템플릿입니다. {i}, {doc}, {error_tags}, {corrections}를 사용할 수 있습니다."
    )
    
    st.markdown("### Corrections 템플릿")
    corrections_template = st.text_area(
        "Corrections 형태소 템플릿",
        value=DEFAULT_CORRECTIONS_TEMPLATE,
        height=50,
        placeholder="각 correction에 대해 반복될 템플릿입니다. {morph}, {pos}, {action}을 사용할 수 있습니다."
    )
    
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
    
    if 'llm_result' in st.session_state and 'raw_prompt' in st.session_state:
        st.markdown("### LLM 응답")
        st.text_area(
            "피드백 결과",
            value=st.session_state.llm_result,
            height=300,
            disabled=True,
            label_visibility="collapsed"
        )
        
        st.markdown("### 사용된 프롬프트")
        st.text_area(
            "Raw 프롬프트",
            value=st.session_state.raw_prompt,
            height=300,
            disabled=True,
            label_visibility="collapsed"
        )
    else:
        st.info("좌측에서 문장을 분석하면 결과가 여기에 표시됩니다.")