import streamlit as st
import os
from chatbot_local import RAGChatbotLocal
from data_processor_local import DataProcessorLocal
from config import APP_TITLE, APP_DESCRIPTION, UPLOAD_FOLDER, ALLOWED_EXTENSIONS

# 페이지 설정
st.set_page_config(
    page_title=f"{APP_TITLE} (로컬 임베딩)",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

# 세션 상태 초기화
if "chatbot" not in st.session_state:
    st.session_state.chatbot = None
if "messages" not in st.session_state:
    st.session_state.messages = []
if "data_loaded" not in st.session_state:
    st.session_state.data_loaded = False


def initialize_chatbot(custom_prompt=None):
    """챗봇을 초기화합니다."""
    try:
        st.session_state.chatbot = RAGChatbotLocal(custom_prompt=custom_prompt)
        return True
    except Exception as e:
        st.error(f"챗봇 초기화 중 오류 발생: {str(e)}")
        return False


def main():
    st.title(f"🤖 {APP_TITLE} (로컬 임베딩)")
    st.markdown(f"*{APP_DESCRIPTION} - 로컬 임베딩 모델 사용*")

    # 로컬 임베딩 정보 표시
    st.info(
        "🔧 **로컬 임베딩 모드**: sentence-transformers를 사용하여 API 비용 없이 임베딩을 생성합니다!"
    )

    # 사이드바
    with st.sidebar:
        st.header("⚙️ 설정")

        # API 키 설정
        api_key = st.text_input(
            "Google API Key",
            type="password",
            help="Gemini API를 사용하기 위한 API 키를 입력하세요.",
        )

        if api_key:
            os.environ["GOOGLE_API_KEY"] = api_key

        st.divider()

        # 데이터 업로드 섹션
        st.header("📁 데이터 업로드")
        uploaded_file = st.file_uploader(
            "엑셀 파일을 업로드하세요",
            type=["xlsx", "xls"],
            help="RAG에 사용할 데이터가 포함된 엑셀 파일을 업로드하세요.",
        )

        if uploaded_file is not None:
            if st.button("데이터 처리"):
                with st.spinner("데이터를 처리하는 중..."):
                    # 임시 파일 저장
                    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
                    file_path = os.path.join(UPLOAD_FOLDER, uploaded_file.name)

                    with open(file_path, "wb") as f:
                        f.write(uploaded_file.getbuffer())

                    # 데이터 처리
                    try:
                        processor = DataProcessorLocal()
                        result = processor.process_excel_file(file_path)
                        st.success(result)
                        st.session_state.data_loaded = True

                        # 파일 삭제
                        os.remove(file_path)

                    except Exception as e:
                        st.error(f"데이터 처리 중 오류: {str(e)}")

        st.divider()

        # 프롬프트 엔지니어링 섹션
        st.header("🎯 프롬프트 설정")

        custom_prompt = st.text_area(
            "커스텀 시스템 프롬프트",
            height=150,
            help="챗봇의 응답 스타일을 조정할 수 있습니다.",
        )

        # Few-shot 예시 설정
        st.subheader("📝 Few-shot 예시")
        num_examples = st.number_input("예시 개수", min_value=0, max_value=5, value=0)

        few_shot_examples = []
        for i in range(num_examples):
            st.write(f"**예시 {i + 1}**")
            question = st.text_input(f"질문 {i + 1}", key=f"q_{i}")
            answer = st.text_area(f"답변 {i + 1}", key=f"a_{i}", height=100)

            if question and answer:
                few_shot_examples.append({"question": question, "answer": answer})

        # 챗봇 초기화
        if st.button("챗봇 설정 적용"):
            if initialize_chatbot(custom_prompt):
                if few_shot_examples:
                    st.session_state.chatbot.add_few_shot_examples(few_shot_examples)
                st.success("챗봇이 성공적으로 설정되었습니다!")

        st.divider()

        # 대화 초기화
        if st.button("대화 초기화"):
            st.session_state.messages = []
            if st.session_state.chatbot:
                st.session_state.chatbot.clear_chat_history()
            st.success("대화가 초기화되었습니다!")

    # 메인 채팅 영역
    col1, col2 = st.columns([2, 1])

    with col1:
        st.header("💬 채팅")

        # 챗봇 상태 확인
        if not api_key:
            st.warning("⚠️ Google API Key를 입력해주세요.")
            return

        if not st.session_state.data_loaded:
            st.warning("⚠️ 먼저 데이터를 업로드하고 처리해주세요.")
            return

        if st.session_state.chatbot is None:
            st.info(
                "💡 사이드바에서 '챗봇 설정 적용'을 클릭하여 챗봇을 초기화해주세요."
            )
            return

        # 채팅 메시지 표시
        for message in st.session_state.messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])

    with col2:
        st.header("📊 정보")

        if st.session_state.chatbot and st.session_state.messages:
            st.subheader("📈 대화 통계")
            chat_history = st.session_state.chatbot.get_chat_history()
            st.metric("총 대화 수", len(chat_history))

            st.subheader("🔍 마지막 검색 컨텍스트")
            if chat_history:
                last_context = chat_history[-1].get("context", "")
                if last_context and last_context != "관련 컨텍스트를 찾을 수 없습니다.":
                    st.text_area("컨텍스트", last_context, height=200, disabled=True)
                else:
                    st.write("검색된 컨텍스트가 없습니다.")

        # 사용법 안내
        st.subheader("📖 사용법")
        st.markdown("""
        1. **API 키 설정**: Google API Key 입력 (LLM 전용)
        2. **데이터 업로드**: 엑셀 파일 업로드 및 처리 (로컬 임베딩)
        3. **프롬프트 설정**: 커스텀 프롬프트 및 Few-shot 예시 설정
        4. **챗봇 초기화**: '챗봇 설정 적용' 버튼 클릭
        5. **채팅 시작**: 질문 입력 후 Enter
        
        💡 **로컬 임베딩**: 임베딩은 로컬에서 처리되어 API 비용이 없습니다!
        """)

    # 사용자 입력 (컬럼 밖에서 처리)
    if st.session_state.chatbot and api_key and st.session_state.data_loaded:
        if prompt := st.chat_input("질문을 입력하세요..."):
            # 사용자 메시지 추가
            st.session_state.messages.append({"role": "user", "content": prompt})

            # 챗봇 응답 생성
            with st.spinner("답변을 생성하는 중..."):
                response_data = st.session_state.chatbot.chat(prompt)

                if response_data["success"]:
                    st.session_state.messages.append(
                        {"role": "assistant", "content": response_data["response"]}
                    )
                    st.rerun()  # 페이지 새로고침으로 메시지 표시
                else:
                    st.error("응답 생성 중 오류가 발생했습니다.")


if __name__ == "__main__":
    main()
