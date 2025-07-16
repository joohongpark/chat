import gradio as gr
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
                morph=c.get('morph', '?'),
                pos=c.get('pos', '?'),
                action=c.get('action', '?')
            )
            corrections_text += correction_formatted + "\n"
        
        # 각 RAG 결과 포맷팅
        rag_result = rag_template.format(
            i=i,
            doc=doc,
            error_tags=meta.get('error_tags', ''),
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
오류 태그: {error_tags}
{corrections}
"""

# 기본 corrections 템플릿
DEFAULT_CORRECTIONS_TEMPLATE = " - 오류 형태소: '{morph}' ({pos}) / 오류 유형: {action}"

# Gradio UI
with gr.Blocks() as demo:
    gr.Markdown("# 한국어 학습자 문장 오류 피드백 챗봇")
    
    with gr.Tab("설정"):
        with gr.Row():
            user_input = gr.Textbox(
                lines=3, 
                placeholder="한국어 문장을 입력해 보세요...",
                label="학습자 문장"
            )
            n_results = gr.Slider(
                minimum=1,
                maximum=10,
                value=3,
                step=1,
                label="검색 결과 수"
            )
        
        gr.Markdown("### 프롬프트 템플릿")
        prompt_template = gr.Textbox(
            lines=8,
            value=DEFAULT_PROMPT_TEMPLATE,
            label="메인 프롬프트 템플릿",
            placeholder="프롬프트 템플릿을 입력하세요. {user_sentence}와 {rag_results}를 사용할 수 있습니다."
        )
        
        gr.Markdown("### RAG 결과 템플릿")
        rag_template = gr.Textbox(
            lines=5,
            value=DEFAULT_RAG_TEMPLATE,
            label="RAG 결과 반복 템플릿",
            placeholder="각 검색 결과에 대해 반복될 템플릿입니다. {i}, {doc}, {error_tags}, {corrections}를 사용할 수 있습니다."
        )
        
        gr.Markdown("### Corrections 템플릿")
        corrections_template = gr.Textbox(
            lines=2,
            value=DEFAULT_CORRECTIONS_TEMPLATE,
            label="Corrections 형태소 템플릿",
            placeholder="각 correction에 대해 반복될 템플릿입니다. {morph}, {pos}, {action}을 사용할 수 있습니다."
        )
    
    with gr.Tab("결과"):
        with gr.Row():
            with gr.Column():
                gr.Markdown("## LLM 응답")
                llm_output = gr.Textbox(lines=15, label="피드백 결과")
            with gr.Column():
                gr.Markdown("## 사용된 프롬프트")
                raw_prompt = gr.Textbox(lines=15, label="Raw 프롬프트")
    
    submit_btn = gr.Button("분석하기", variant="primary")
    
    submit_btn.click(
        fn=chatbot_feedback,
        inputs=[user_input, prompt_template, rag_template, corrections_template, n_results],
        outputs=[llm_output, raw_prompt]
    )

demo.launch()