import streamlit as st
import os
from chatbot import RAGChatbot
from data_processor import DataProcessor
from config import (
    APP_TITLE,
    APP_DESCRIPTION,
    UPLOAD_FOLDER,
    SUPPORTED_APIS,
    DEFAULT_API,
    EMBEDDING_MODES,
    DEFAULT_EMBEDDING_MODE,
    CHROMA_DB_PATH,
    CHAT_FLOW_MODES,
    DEFAULT_CHAT_FLOW_MODE,
)
import chromadb
import pandas as pd

# 페이지 설정
st.set_page_config(
    page_title=APP_TITLE,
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
if "selected_api" not in st.session_state:
    st.session_state.selected_api = DEFAULT_API
if "selected_embedding_mode" not in st.session_state:
    st.session_state.selected_embedding_mode = DEFAULT_EMBEDDING_MODE
if "current_session_id" not in st.session_state:
    st.session_state.current_session_id = None
if "selected_chat_flow_mode" not in st.session_state:
    st.session_state.selected_chat_flow_mode = DEFAULT_CHAT_FLOW_MODE


def check_rag_data_exists(embedding_mode: str):
    """RAG 데이터가 존재하는지 확인합니다."""
    try:
        chroma_client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
        collection_name = f"rag_documents_{embedding_mode}"
        collection = chroma_client.get_collection(name=collection_name)
        count = collection.count()
        return count > 0
    except:
        return False


def initialize_chatbot(api_type: str, api_key: str, embedding_mode: str):
    """챗봇을 초기화합니다."""
    try:
        st.session_state.chatbot = RAGChatbot(
            api_type=api_type, api_key=api_key, embedding_mode=embedding_mode
        )
        return True
    except Exception as e:
        st.error(f"챗봇 초기화 중 오류 발생: {str(e)}")
        return False


def create_new_session(chatbot: RAGChatbot, chat_flow_mode: str):
    """새 세션을 생성합니다."""
    settings = {
        "chat_flow_mode": chat_flow_mode,
        "max_history_entries": CHAT_FLOW_MODES[chat_flow_mode]["max_history_entries"],
        "relevance_threshold": CHAT_FLOW_MODES[chat_flow_mode]["relevance_threshold"],
        "summary_length": CHAT_FLOW_MODES[chat_flow_mode].get("summary_length", 200),
    }

    session_id = chatbot.create_session(settings=settings)
    return session_id


def main():
    st.title(f"🤖 {APP_TITLE}")
    st.markdown(f"*{APP_DESCRIPTION}*")

    # 사이드바
    with st.sidebar:
        st.header("⚙️ 설정")

        # API 선택
        st.subheader("🔌 API 설정")
        api_options = {key: value["name"] for key, value in SUPPORTED_APIS.items()}
        selected_api = st.selectbox(
            "LLM API 선택",
            options=list(api_options.keys()),
            format_func=lambda x: api_options[x],
            index=list(api_options.keys()).index(st.session_state.selected_api),
        )

        # API 키 입력
        api_key_label = SUPPORTED_APIS[selected_api]["key_name"]
        api_key = st.text_input(
            api_key_label,
            type="password",
            help=f"{api_key_label}를 입력하세요.",
        )

        st.divider()

        # 임베딩 모드 선택
        st.subheader("🧠 임베딩 설정")
        embedding_options = {
            key: value["name"] for key, value in EMBEDDING_MODES.items()
        }
        selected_embedding_mode = st.selectbox(
            "임베딩 모드 선택",
            options=list(embedding_options.keys()),
            format_func=lambda x: f"{embedding_options[x]} - {EMBEDDING_MODES[x]['description']}",
            index=list(embedding_options.keys()).index(
                st.session_state.selected_embedding_mode
            ),
        )

        # 임베딩 모드별 설명
        if selected_embedding_mode == "local":
            st.info("💡 **로컬 임베딩**: 무료이며 API 키가 필요하지 않습니다.")
        else:
            st.info("💡 **API 임베딩**: 고품질이지만 API 키가 필요합니다.")

        st.divider()

        # 세션 관리 섹션
        st.header("🗂️ 세션 관리")

        if st.session_state.chatbot:
            # 현재 세션 정보
            if st.session_state.current_session_id:
                session = st.session_state.chatbot.get_session(
                    st.session_state.current_session_id
                )
                if session:
                    st.success(
                        f"✅ 현재 세션: {st.session_state.current_session_id[:8]}..."
                    )
                    st.write(
                        f"**생성**: {session['created_at'].strftime('%Y-%m-%d %H:%M')}"
                    )
                    st.write(f"**대화 수**: {len(session['chat_history'])}")
                    st.write(
                        f"**채팅 흐름**: {CHAT_FLOW_MODES[session['settings']['chat_flow_mode']]['name']}"
                    )
                else:
                    st.warning("⚠️ 현재 세션이 만료되었습니다.")
                    st.session_state.current_session_id = None

            # 새 세션 생성
            if st.button("🆕 새 세션 생성"):
                st.session_state.current_session_id = create_new_session(
                    st.session_state.chatbot, st.session_state.selected_chat_flow_mode
                )
                st.session_state.messages = []
                st.success("새 세션이 생성되었습니다!")
                st.rerun()

            # 세션 목록
            all_sessions = st.session_state.chatbot.get_all_sessions()
            if all_sessions:
                st.subheader("📋 세션 목록")
                for session_info in all_sessions[:5]:  # 최근 5개만 표시
                    session_id_short = session_info["session_id"][:8]
                    is_current = (
                        session_info["session_id"]
                        == st.session_state.current_session_id
                    )

                    col1, col2 = st.columns([3, 1])
                    with col1:
                        if is_current:
                            st.write(f"**🟢 {session_id_short}...** (현재)")
                        else:
                            st.write(f"⚪ {session_id_short}...")
                        st.caption(
                            f"대화 {session_info['chat_count']}개 • {session_info['last_accessed'].strftime('%m-%d %H:%M')}"
                        )

                    with col2:
                        if not is_current:
                            if st.button("선택", key=f"select_{session_id_short}"):
                                st.session_state.current_session_id = session_info[
                                    "session_id"
                                ]
                                st.session_state.messages = []
                                st.rerun()

                if len(all_sessions) > 5:
                    st.caption(f"... 외 {len(all_sessions) - 5}개 세션")

            # 세션 정리
            if st.button("🧹 만료된 세션 정리"):
                cleaned_count = st.session_state.chatbot.cleanup_expired_sessions()
                st.success(f"{cleaned_count}개의 만료된 세션이 정리되었습니다.")
                st.rerun()

        st.divider()

        # 채팅 흐름 방식 선택
        st.header("🔄 채팅 흐름")
        chat_flow_options = {
            key: value["name"] for key, value in CHAT_FLOW_MODES.items()
        }
        selected_chat_flow_mode = st.selectbox(
            "채팅 흐름 방식",
            options=list(chat_flow_options.keys()),
            format_func=lambda x: f"{chat_flow_options[x]} - {CHAT_FLOW_MODES[x]['description']}",
            index=list(chat_flow_options.keys()).index(
                st.session_state.selected_chat_flow_mode
            ),
        )

        # 선택된 방식의 상세 정보
        mode_info = CHAT_FLOW_MODES[selected_chat_flow_mode]
        st.info(f"""
        **{mode_info["name"]}**
        {mode_info["description"]}
        
        • 최대 히스토리: {mode_info["max_history_entries"]}개
        • 관련성 임계값: {mode_info.get("relevance_threshold", "N/A")}
        • 요약 길이: {mode_info.get("summary_length", "N/A")}자
        """)

        # 설정 적용
        if st.button("채팅 흐름 설정 적용"):
            if st.session_state.chatbot and st.session_state.current_session_id:
                settings = {
                    "chat_flow_mode": selected_chat_flow_mode,
                    "max_history_entries": mode_info["max_history_entries"],
                    "relevance_threshold": mode_info["relevance_threshold"],
                    "summary_length": mode_info.get("summary_length", 200),
                }
                if st.session_state.chatbot.update_session_settings(
                    st.session_state.current_session_id, settings
                ):
                    st.session_state.selected_chat_flow_mode = selected_chat_flow_mode
                    st.success("채팅 흐름 설정이 적용되었습니다!")
                    st.rerun()
                else:
                    st.error("설정 적용 중 오류가 발생했습니다.")
            else:
                st.warning("먼저 세션을 생성해주세요.")

        st.divider()

        # RAG 데이터 존재 여부 확인
        st.header("📁 데이터 상태")
        rag_data_exists = check_rag_data_exists(selected_embedding_mode)

        if rag_data_exists:
            st.success(
                f"✅ {EMBEDDING_MODES[selected_embedding_mode]['name']} 데이터가 준비되어 있습니다."
            )
        else:
            st.warning(
                f"⚠️ {EMBEDDING_MODES[selected_embedding_mode]['name']} 데이터가 없습니다. 데이터를 업로드해주세요."
            )

        # 데이터 업로드 섹션 (RAG 데이터가 없을 때만 표시)
        if not rag_data_exists:
            st.subheader("📤 데이터 업로드")
            uploaded_file = st.file_uploader(
                "엑셀 파일을 업로드하세요",
                type=["xlsx", "xls"],
                help="RAG에 사용할 데이터가 포함된 엑셀 파일을 업로드하세요. 모든 시트가 자동으로 처리됩니다.",
            )

            if uploaded_file is not None:
                # 파일 정보 표시
                try:
                    excel_file = pd.ExcelFile(uploaded_file)
                    sheet_names = excel_file.sheet_names

                    st.write(f"**📚 발견된 시트:** {len(sheet_names)}개")
                    for i, sheet in enumerate(sheet_names, 1):
                        st.write(f"  {i}. {sheet}")

                    # 첫 번째 시트 미리보기
                    df_preview = pd.read_excel(
                        uploaded_file, sheet_name=sheet_names[0], nrows=3
                    )
                    st.write(f"**📖 '{sheet_names[0]}' 시트 미리보기:**")
                    st.dataframe(df_preview)

                    # Q&A 형태인지 확인
                    if (
                        "Question" in df_preview.columns
                        and "Answer" in df_preview.columns
                    ):
                        st.info(
                            "📝 Q&A 형태 데이터로 인식되었습니다. Question과 Answer를 분리하여 처리합니다."
                        )
                    else:
                        st.info(
                            "📄 일반 데이터로 인식되었습니다. 모든 컬럼을 통합하여 처리합니다."
                        )

                except Exception as e:
                    st.error(f"파일 읽기 중 오류: {str(e)}")

                if st.button("데이터 처리"):
                    with st.spinner("데이터를 처리하는 중..."):
                        # 임시 파일 저장
                        os.makedirs(UPLOAD_FOLDER, exist_ok=True)
                        file_path = os.path.join(UPLOAD_FOLDER, uploaded_file.name)

                        with open(file_path, "wb") as f:
                            f.write(uploaded_file.getbuffer())

                        # 데이터 처리 (모든 시트 자동 처리)
                        try:
                            processor = DataProcessor(
                                embedding_mode=selected_embedding_mode, api_key=api_key
                            )
                            result = processor.process_excel_file(
                                file_path
                            )  # sheet_name=None으로 모든 시트 처리
                            st.success(result)
                            st.session_state.data_loaded = True

                            # 파일 삭제
                            os.remove(file_path)

                            # 페이지 새로고침
                            st.rerun()

                        except Exception as e:
                            st.error(f"데이터 처리 중 오류: {str(e)}")

        st.divider()

        # 챗봇 초기화
        if st.button("챗봇 설정 적용"):
            if not api_key:
                st.error("API 키를 입력해주세요.")
            elif not rag_data_exists and not st.session_state.data_loaded:
                st.error("먼저 데이터를 업로드하고 처리해주세요.")
            else:
                if initialize_chatbot(selected_api, api_key, selected_embedding_mode):
                    st.session_state.selected_api = selected_api
                    st.session_state.selected_embedding_mode = selected_embedding_mode

                    # 새 세션 자동 생성
                    if not st.session_state.current_session_id:
                        st.session_state.current_session_id = create_new_session(
                            st.session_state.chatbot, selected_chat_flow_mode
                        )

                    st.success("챗봇이 성공적으로 설정되었습니다!")

        st.divider()

        # 대화 초기화
        if st.button("대화 초기화"):
            st.session_state.messages = []
            if st.session_state.chatbot and st.session_state.current_session_id:
                st.session_state.chatbot.clear_chat_history(
                    st.session_state.current_session_id
                )
            st.success("대화가 초기화되었습니다!")

    # 메인 채팅 영역
    col1, col2 = st.columns([2, 1])

    with col1:
        st.header("💬 채팅")

        # 챗봇 상태 확인
        if not api_key:
            st.warning("⚠️ API 키를 입력해주세요.")
            return

        if not rag_data_exists and not st.session_state.data_loaded:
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
            chat_history = st.session_state.chatbot.get_chat_history(
                st.session_state.current_session_id
            )
            st.metric("총 대화 수", len(chat_history))

            # 현재 설정 정보
            st.subheader("⚙️ 현재 설정")
            st.write(f"**LLM**: {SUPPORTED_APIS[selected_api]['name']}")
            st.write(f"**임베딩**: {EMBEDDING_MODES[selected_embedding_mode]['name']}")

            if st.session_state.current_session_id:
                session = st.session_state.chatbot.get_session(
                    st.session_state.current_session_id
                )
                if session:
                    st.write(
                        f"**채팅 흐름**: {CHAT_FLOW_MODES[session['settings']['chat_flow_mode']]['name']}"
                    )
                    st.write(
                        f"**세션 ID**: {st.session_state.current_session_id[:8]}..."
                    )

            st.subheader("🔍 마지막 검색 컨텍스트")
            if chat_history:
                last_context = chat_history[-1].get("context", "")
                if last_context and last_context != "관련 컨텍스트를 찾을 수 없습니다.":
                    st.text_area("컨텍스트", last_context, height=200, disabled=True)
                else:
                    st.write("검색된 컨텍스트가 없습니다.")

        # 사용법 안내
        st.subheader("📖 사용법")
        if rag_data_exists:
            st.markdown("""
            1. **API 설정**: LLM API 선택 및 API 키 입력
            2. **임베딩 설정**: 임베딩 모드 선택
            3. **챗봇 초기화**: '챗봇 설정 적용' 버튼 클릭
            4. **세션 관리**: 새 세션 생성 또는 기존 세션 선택
            5. **채팅 흐름**: 원하는 방식 선택 및 적용
            6. **채팅 시작**: 질문 입력 후 Enter
            """)
        else:
            st.markdown("""
            1. **API 설정**: LLM API 선택 및 API 키 입력
            2. **임베딩 설정**: 임베딩 모드 선택
            3. **데이터 업로드**: 엑셀 파일 업로드 및 처리
            4. **챗봇 초기화**: '챗봇 설정 적용' 버튼 클릭
            5. **세션 관리**: 새 세션 생성 또는 기존 세션 선택
            6. **채팅 흐름**: 원하는 방식 선택 및 적용
            7. **채팅 시작**: 질문 입력 후 Enter
            """)

    # 사용자 입력 (컬럼 밖에서 처리)
    if (
        st.session_state.chatbot
        and api_key
        and (rag_data_exists or st.session_state.data_loaded)
    ):
        if prompt := st.chat_input("질문을 입력하세요..."):
            # 사용자 메시지 추가
            st.session_state.messages.append({"role": "user", "content": prompt})

            # 챗봇 응답 스트리밍 생성
            with st.spinner("답변을 생성하는 중..."):
                context = st.session_state.chatbot.retrieve_relevant_context(prompt)
                stream_generator = st.session_state.chatbot.generate_response_stream(
                    user_query=prompt,
                    context=context,
                    session_id=st.session_state.current_session_id,
                    custom_prompt_config=None,
                )
                response_container = st.empty()
                full_response = ""
                for chunk in stream_generator:
                    full_response += chunk
                    response_container.markdown(full_response)

            # 전체 응답을 메시지로 저장
            st.session_state.messages.append(
                {"role": "assistant", "content": full_response}
            )
            st.rerun()  # 페이지 새로고침으로 메시지 표시


if __name__ == "__main__":
    main()
