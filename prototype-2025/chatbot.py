import google.generativeai as genai
import anthropic
import pandas as pd
import uuid
from datetime import datetime, timedelta
from data_processor import DataProcessor
from config import (
    SUPPORTED_APIS,
    DEFAULT_API,
    EMBEDDING_MODES,
    DEFAULT_EMBEDDING_MODE,
    DEFAULT_SYSTEM_PROMPT,
    STRUCTURED_PROMPT_CONFIG,
    SIMILARITY_THRESHOLD,
    MAX_SEARCH_RESULTS,
    DEFAULT_SESSION_TIMEOUT_HOURS,
    MAX_SESSIONS_PER_USER,
    CHAT_FLOW_MODES,
    DEFAULT_CHAT_FLOW_MODE,
    MAX_TOKENS_PER_REQUEST,
    MAX_TOKENS_PER_RESPONSE,
)
from typing import List, Dict, Any, Optional
import json


class PromptManager:
    """구조화된 프롬프트를 관리하고 생성하는 클래스"""

    def __init__(self, config: Dict[str, Any] = None):
        self.config = config or STRUCTURED_PROMPT_CONFIG
        self.prompt_cache = {}

    def build_system_prompt(self, custom_config: Dict[str, Any] = None) -> str:
        """시스템 프롬프트를 구성합니다"""
        config = custom_config or self.config

        system = config.get("system", {})
        role = system.get("role", "AI 어시스턴트")
        personality = system.get("personality", "도움이 되는")
        constraints = system.get("constraints", [])
        instructions = system.get("instructions", [])

        prompt_parts = [
            f"당신은 {role}입니다.",
            f"성격: {personality}",
        ]

        if constraints:
            prompt_parts.append("\n제약사항:")
            for constraint in constraints:
                prompt_parts.append(f"• {constraint}")

        if instructions:
            prompt_parts.append("\n지침:")
            for instruction in instructions:
                prompt_parts.append(f"• {instruction}")

        return "\n".join(prompt_parts)

    def format_context(self, context: str, config: Dict[str, Any] = None) -> str:
        """컨텍스트를 포맷팅합니다"""
        context_config = (config or self.config).get("context", {})

        if not context or context.strip() == "":
            return "관련 컨텍스트가 없습니다."

        max_length = context_config.get("max_context_length", 2000)
        if len(context) > max_length:
            context = context[:max_length] + "..."

        return f"참고 컨텍스트:\n{context}"

    def format_conversation_history(
        self, history: List[Dict[str, Any]], config: Dict[str, Any] = None
    ) -> str:
        """대화 히스토리를 포맷팅합니다"""
        conv_config = (config or self.config).get("conversation", {})

        if not history:
            return "이전 대화 내용이 없습니다."

        max_entries = conv_config.get("max_entries", 5)
        include_summary = conv_config.get("include_summary", True)
        summary_length = conv_config.get("summary_length", 200)

        # 최근 대화만 선택
        recent_history = history[-max_entries:]

        # 요약 포함 여부 확인
        if include_summary and len(history) > max_entries:
            old_history = history[:-max_entries]
            summary = self._generate_summary(old_history, summary_length)
            conversation_parts = [f"이전 대화 요약: {summary}"]
        else:
            conversation_parts = []

        # 최근 대화 추가
        for entry in recent_history:
            if entry.get("type") == "summary":
                conversation_parts.append(f"요약: {entry['response']}")
            else:
                conversation_parts.append(f"사용자: {entry['user_query']}")
                conversation_parts.append(f"상담사: {entry['response']}")

        return "\n".join(conversation_parts)

    def format_examples(self, config: Dict[str, Any] = None) -> str:
        """예시를 포맷팅합니다"""
        examples = (config or self.config).get("examples", [])

        if not examples:
            return ""

        example_parts = ["\n예시:"]
        for i, example in enumerate(examples, 1):
            user = example.get("user", "")
            assistant = example.get("assistant", "")
            example_parts.extend(
                [f"예시 {i}:", f"사용자: {user}", f"상담사: {assistant}", ""]
            )

        return "\n".join(example_parts)

    def build_complete_prompt(
        self,
        user_query: str,
        context: str,
        conversation_history: List[Dict[str, Any]] = None,
        custom_config: Dict[str, Any] = None,
    ) -> str:
        """완전한 프롬프트를 구성합니다"""
        config = custom_config or self.config

        # 캐시 키 생성
        cache_key = f"{user_query}_{hash(str(config))}"
        if cache_key in self.prompt_cache:
            return self.prompt_cache[cache_key]

        prompt_parts = [
            self.build_system_prompt(config),
            "",
            self.format_context(context, config),
            "",
            self.format_conversation_history(conversation_history or [], config),
            "",
            self.format_examples(config),
            "",
            f"현재 사용자 질문: {user_query}",
            "",
            "답변:",
        ]

        complete_prompt = "\n".join(prompt_parts)

        # 캐시에 저장
        self.prompt_cache[cache_key] = complete_prompt

        return complete_prompt

    def get_fallback_response(
        self, response_type: str, config: Dict[str, Any] = None
    ) -> str:
        """폴백 응답을 반환합니다"""
        fallbacks = (config or self.config).get("fallback_responses", {})
        return fallbacks.get(response_type, "죄송합니다. 응답을 생성할 수 없습니다.")

    def _generate_summary(self, history: List[Dict[str, Any]], max_length: int) -> str:
        """대화 히스토리를 요약합니다"""
        if not history:
            return ""

        # 간단한 키워드 기반 요약
        topics = set()
        for entry in history:
            text = entry.get("user_query", "") + " " + entry.get("response", "")
            words = [word for word in text.split() if len(word) > 2]
            topics.update(words[:3])

        summary = f"이전 대화에서 {', '.join(list(topics)[:5])} 관련 문의가 있었습니다."
        return summary[:max_length]

    def update_config(self, new_config: Dict[str, Any]):
        """프롬프트 설정을 업데이트합니다"""
        self.config.update(new_config)
        # 캐시 초기화
        self.prompt_cache.clear()

    def get_config(self) -> Dict[str, Any]:
        """현재 설정을 반환합니다"""
        return self.config.copy()


class ChatFlowManager:
    """채팅 흐름 방식을 관리하는 클래스"""

    def __init__(self):
        self.flow_modes = CHAT_FLOW_MODES

    def relevance_based_filter(
        self,
        history: List[Dict[str, Any]],
        current_query: str,
        max_entries: int = 5,
        threshold: float = 0.3,
    ) -> List[Dict[str, Any]]:
        """관련성 기반 필터링"""
        if len(history) <= max_entries:
            return history

        # 간단한 키워드 기반 관련성 계산
        query_keywords = set(current_query.lower().split())
        relevant_scores = []

        for entry in history:
            entry_text = entry["user_query"] + entry["response"]
            entry_keywords = set(entry_text.lower().split())
            relevance_score = len(query_keywords.intersection(entry_keywords)) / max(
                len(query_keywords), 1
            )
            relevant_scores.append((relevance_score, entry))

        # 관련성 점수로 정렬하고 상위 N개 선택
        relevant_scores.sort(reverse=True)
        relevant_history = [
            entry for score, entry in relevant_scores if score >= threshold
        ]

        # 최대 개수 제한
        relevant_history = relevant_history[:max_entries]

        # 시간순 정렬
        relevant_history.sort(key=lambda x: x["timestamp"])
        return relevant_history

    def summary_based_filter(
        self,
        history: List[Dict[str, Any]],
        current_query: str,
        max_entries: int = 10,
        summary_length: int = 200,
    ) -> List[Dict[str, Any]]:
        """요약 기반 필터링"""
        if len(history) <= max_entries:
            return history

        # 최근 N개 대화만 유지
        recent_history = history[-max_entries:]

        # 오래된 대화가 있으면 요약 생성
        if len(history) > max_entries:
            old_conversations = history[:-max_entries]
            summary_text = self._generate_conversation_summary(
                old_conversations, summary_length
            )
            summary_entry = {
                "user_query": "이전 대화 요약",
                "response": summary_text,
                "timestamp": old_conversations[0]["timestamp"],
                "type": "summary",
            }
            return [summary_entry] + recent_history

        return recent_history

    def hybrid_filter(
        self,
        history: List[Dict[str, Any]],
        current_query: str,
        max_entries: int = 7,
        threshold: float = 0.3,
        summary_length: int = 150,
    ) -> List[Dict[str, Any]]:
        """하이브리드 방식"""
        if len(history) <= max_entries:
            return history

        # 1. 관련성 기반 필터링
        relevant_history = self.relevance_based_filter(
            history, current_query, max_entries // 2, threshold
        )

        # 2. 요약 기반 필터링 (나머지 공간)
        remaining_entries = max_entries - len(relevant_history)
        if remaining_entries > 0:
            # 관련성 필터링에서 제외된 대화들
            excluded_history = [
                entry for entry in history if entry not in relevant_history
            ]
            if excluded_history:
                summary_history = self.summary_based_filter(
                    excluded_history, current_query, remaining_entries, summary_length
                )
                relevant_history.extend(summary_history)

        return relevant_history[:max_entries]

    def _generate_conversation_summary(
        self, conversations: List[Dict[str, Any]], max_length: int = 200
    ) -> str:
        """대화 내용을 요약합니다"""
        if not conversations:
            return ""

        # 간단한 규칙 기반 요약 (AI 요약 대신)
        topics = set()
        for conv in conversations:
            text = conv["user_query"] + " " + conv["response"]
            # 키워드 추출 (간단한 방식)
            keywords = [word for word in text.split() if len(word) > 2]
            topics.update(keywords[:3])  # 상위 3개 키워드만

        summary = f"이전 대화에서 {', '.join(list(topics)[:5])} 관련 문의가 있었습니다."
        return summary[:max_length]


class SessionManager:
    """세션을 관리하는 클래스"""

    def __init__(self):
        self.sessions: Dict[str, Dict[str, Any]] = {}
        self.session_timeout_hours = DEFAULT_SESSION_TIMEOUT_HOURS
        self.max_sessions_per_user = MAX_SESSIONS_PER_USER

    def create_session(
        self,
        session_id: str = None,
        user_id: str = "default",
        settings: Dict[str, Any] = None,
    ) -> str:
        """새 세션을 생성합니다"""
        if session_id is None:
            session_id = str(uuid.uuid4())

        # 사용자별 세션 수 제한
        user_sessions = [
            sid
            for sid, session in self.sessions.items()
            if session.get("user_id") == user_id
        ]
        if len(user_sessions) >= self.max_sessions_per_user:
            # 가장 오래된 세션 삭제
            oldest_session = min(
                user_sessions, key=lambda sid: self.sessions[sid]["created_at"]
            )
            self.delete_session(oldest_session)

        # 기본 설정
        default_settings = {
            "chat_flow_mode": DEFAULT_CHAT_FLOW_MODE,
            "max_history_entries": CHAT_FLOW_MODES[DEFAULT_CHAT_FLOW_MODE][
                "max_history_entries"
            ],
            "relevance_threshold": CHAT_FLOW_MODES[DEFAULT_CHAT_FLOW_MODE][
                "relevance_threshold"
            ],
            "summary_length": CHAT_FLOW_MODES[DEFAULT_CHAT_FLOW_MODE].get(
                "summary_length", 200
            ),
        }

        if settings:
            default_settings.update(settings)

        self.sessions[session_id] = {
            "user_id": user_id,
            "chat_history": [],
            "settings": default_settings,
            "created_at": datetime.now(),
            "last_accessed": datetime.now(),
        }

        return session_id

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """세션을 반환합니다"""
        if session_id not in self.sessions:
            return None

        session = self.sessions[session_id]

        # 세션 만료 확인
        if self._is_session_expired(session):
            self.delete_session(session_id)
            return None

        # 마지막 접근 시간 업데이트
        session["last_accessed"] = datetime.now()
        return session

    def update_session_settings(
        self, session_id: str, settings: Dict[str, Any]
    ) -> bool:
        """세션 설정을 업데이트합니다"""
        session = self.get_session(session_id)
        if not session:
            return False

        session["settings"].update(settings)
        return True

    def add_chat_entry(self, session_id: str, chat_entry: Dict[str, Any]) -> bool:
        """세션에 채팅 엔트리를 추가합니다"""
        session = self.get_session(session_id)
        if not session:
            return False

        session["chat_history"].append(chat_entry)
        return True

    def get_session_history(self, session_id: str) -> List[Dict[str, Any]]:
        """세션의 채팅 히스토리를 반환합니다"""
        session = self.get_session(session_id)
        if not session:
            return []

        return session["chat_history"]

    def delete_session(self, session_id: str) -> bool:
        """세션을 삭제합니다"""
        if session_id in self.sessions:
            del self.sessions[session_id]
            return True
        return False

    def cleanup_expired_sessions(self) -> int:
        """만료된 세션들을 정리합니다"""
        expired_sessions = []
        for session_id, session in self.sessions.items():
            if self._is_session_expired(session):
                expired_sessions.append(session_id)

        for session_id in expired_sessions:
            self.delete_session(session_id)

        return len(expired_sessions)

    def _is_session_expired(self, session: Dict[str, Any]) -> bool:
        """세션이 만료되었는지 확인합니다"""
        timeout = timedelta(hours=self.session_timeout_hours)
        return datetime.now() - session["last_accessed"] > timeout

    def get_all_sessions(self, user_id: str = None) -> List[Dict[str, Any]]:
        """모든 세션 정보를 반환합니다"""
        sessions = []
        for session_id, session in self.sessions.items():
            if user_id is None or session["user_id"] == user_id:
                sessions.append(
                    {
                        "session_id": session_id,
                        "user_id": session["user_id"],
                        "created_at": session["created_at"],
                        "last_accessed": session["last_accessed"],
                        "chat_count": len(session["chat_history"]),
                        "settings": session["settings"],
                    }
                )

        return sorted(sessions, key=lambda x: x["last_accessed"], reverse=True)


class RAGChatbot:
    def __init__(
        self,
        api_type: str = DEFAULT_API,
        api_key: str = None,
        embedding_mode: str = DEFAULT_EMBEDDING_MODE,
        prompt_config: Dict[str, Any] = None,
    ):
        # API 설정
        self.api_type = api_type
        self.api_key = api_key
        self.embedding_mode = embedding_mode

        if api_type not in SUPPORTED_APIS:
            raise ValueError(f"지원하지 않는 API 타입입니다: {api_type}")

        if embedding_mode not in EMBEDDING_MODES:
            raise ValueError(f"지원하지 않는 임베딩 모드입니다: {embedding_mode}")

        # API 클라이언트 초기화
        if api_type == "google":
            if not api_key:
                raise ValueError("Google API 키가 필요합니다.")
            genai.configure(api_key=api_key)
            self.model = genai.GenerativeModel(SUPPORTED_APIS[api_type]["model"])
        elif api_type == "anthropic":
            if not api_key:
                raise ValueError("Anthropic API 키가 필요합니다.")
            try:
                self.client = anthropic.Anthropic(api_key=api_key)
            except TypeError as e:
                if "proxies" in str(e):
                    # proxies 파라미터 오류 시 기본 설정으로 재시도
                    import httpx

                    self.client = anthropic.Anthropic(
                        api_key=api_key, http_client=httpx.Client()
                    )
                else:
                    raise e
            self.model_name = SUPPORTED_APIS[api_type]["model"]

        # 데이터 처리기 초기화
        self.data_processor = DataProcessor(
            embedding_mode=embedding_mode, api_key=api_key
        )

        # 세션 관리자와 채팅 흐름 관리자 초기화
        self.session_manager = SessionManager()
        self.chat_flow_manager = ChatFlowManager()

        # 프롬프트 관리자 초기화
        self.prompt_manager = PromptManager(prompt_config)

        # 기존 프롬프트 설정 (하위 호환성을 위해 유지)
        self.system_prompt = DEFAULT_SYSTEM_PROMPT

        # 전역 대화 히스토리 (하위 호환성을 위해 유지)
        self.chat_history = []

    def create_session(
        self,
        session_id: str = None,
        user_id: str = "default",
        settings: Dict[str, Any] = None,
    ) -> str:
        """새 세션을 생성합니다"""
        return self.session_manager.create_session(session_id, user_id, settings)

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """세션을 반환합니다"""
        return self.session_manager.get_session(session_id)

    def update_session_settings(
        self, session_id: str, settings: Dict[str, Any]
    ) -> bool:
        """세션 설정을 업데이트합니다"""
        return self.session_manager.update_session_settings(session_id, settings)

    def delete_session(self, session_id: str) -> bool:
        """세션을 삭제합니다"""
        return self.session_manager.delete_session(session_id)

    def get_all_sessions(self, user_id: str = None) -> List[Dict[str, Any]]:
        """모든 세션 정보를 반환합니다"""
        return self.session_manager.get_all_sessions(user_id)

    def cleanup_expired_sessions(self) -> int:
        """만료된 세션들을 정리합니다"""
        return self.session_manager.cleanup_expired_sessions()

    def retrieve_relevant_context(self, query: str) -> str:
        """쿼리와 관련된 컨텍스트를 검색합니다."""
        try:
            # 유사 문서 검색
            search_results = self.data_processor.search_similar_documents(
                query=query, n_results=MAX_SEARCH_RESULTS
            )

            if not search_results or not search_results.get("documents"):
                return "관련 컨텍스트를 찾을 수 없습니다."

            # 검색된 문서들을 컨텍스트로 결합
            context_parts = []
            documents = search_results["documents"][0]  # 첫 번째 쿼리 결과
            distances = search_results.get("distances", [[]])[0]
            metadatas = search_results.get("metadatas", [[]])[0]

            for i, (doc, distance, metadata) in enumerate(
                zip(documents, distances, metadatas)
            ):
                # 유사도 임계값 확인 (거리가 작을수록 유사함)
                similarity = 1 - distance  # 거리를 유사도로 변환
                if similarity >= SIMILARITY_THRESHOLD:
                    # metadata에서 answer 정보 추출
                    answer = metadata.get("answer", "") if metadata else ""

                    # 컨텍스트 구성: 문서 내용과 답변 정보를 모두 포함
                    context_entry = f"[문서 {i + 1}]\n"

                    # 문서 내용 추가
                    if doc:
                        context_entry += f"내용: {doc}\n"

                    # 답변 정보가 있으면 추가
                    if answer:
                        context_entry += f"답변: {answer}\n"

                    # 메타데이터 정보 추가 (시트명, 카테고리 등)
                    if metadata:
                        sheet_name = metadata.get("sheet_name", "")
                        category = metadata.get("카테고리", "")
                        if sheet_name:
                            context_entry += f"프로덕트: {sheet_name}\n"
                        if category:
                            context_entry += f"카테고리: {category}\n"

                    context_parts.append(context_entry)

            if not context_parts:
                return "관련성이 높은 컨텍스트를 찾을 수 없습니다."

            return "\n".join(context_parts)

        except Exception as e:
            print(f"컨텍스트 검색 중 오류: {str(e)}")
            return "컨텍스트 검색 중 오류가 발생했습니다."

    def generate_response(
        self,
        user_query: str,
        context: str,
        session_id: str = None,
        chat_history: List[Dict[str, Any]] = None,
        custom_prompt_config: Dict[str, Any] = None,
    ) -> str:
        """컨텍스트를 기반으로 응답을 생성합니다."""
        try:
            # 세션 기반 또는 전역 히스토리 사용
            if session_id:
                session = self.session_manager.get_session(session_id)
                if session:
                    history = session["chat_history"]
                    # 세션 설정을 프롬프트 설정에 통합
                    session_settings = session["settings"]
                    prompt_config = (
                        custom_prompt_config or self.prompt_manager.get_config()
                    )

                    # 세션 설정을 프롬프트 설정에 반영
                    if "conversation" in prompt_config:
                        prompt_config["conversation"].update(
                            {
                                "max_entries": session_settings.get(
                                    "max_history_entries", 5
                                ),
                                "filter_mode": session_settings.get(
                                    "chat_flow_mode", "relevance"
                                ),
                                "summary_length": session_settings.get(
                                    "summary_length", 200
                                ),
                            }
                        )
                else:
                    history = chat_history or []
                    prompt_config = (
                        custom_prompt_config or self.prompt_manager.get_config()
                    )
            else:
                history = chat_history or self.chat_history
                prompt_config = custom_prompt_config or self.prompt_manager.get_config()

            # 구조화된 프롬프트 생성
            complete_prompt = self.prompt_manager.build_complete_prompt(
                user_query=user_query,
                context=context,
                conversation_history=history,
                custom_config=prompt_config,
            )

            # API 타입에 따라 응답 생성
            if self.api_type == "google":
                response = self.model.generate_content(complete_prompt)
                return response.text
            elif self.api_type == "anthropic":
                response = self.client.messages.create(
                    model=self.model_name,
                    max_tokens=MAX_TOKENS_PER_RESPONSE,
                    messages=[{"role": "user", "content": complete_prompt}],
                )
                return response.content[0].text

        except Exception as e:
            print(f"응답 생성 중 오류: {str(e)}")
            return self.prompt_manager.get_fallback_response("error")

    def update_prompt_config(self, new_config: Dict[str, Any]):
        """프롬프트 설정을 업데이트합니다."""
        self.prompt_manager.update_config(new_config)

    def get_prompt_config(self) -> Dict[str, Any]:
        """현재 프롬프트 설정을 반환합니다."""
        return self.prompt_manager.get_config()

    def add_prompt_example(self, user_query: str, assistant_response: str):
        """프롬프트에 예시를 추가합니다."""
        current_config = self.prompt_manager.get_config()
        if "examples" not in current_config:
            current_config["examples"] = []

        current_config["examples"].append(
            {"user": user_query, "assistant": assistant_response}
        )

        self.prompt_manager.update_config(current_config)

    def set_prompt_fallback_response(self, response_type: str, response: str):
        """폴백 응답을 설정합니다."""
        current_config = self.prompt_manager.get_config()
        if "fallback_responses" not in current_config:
            current_config["fallback_responses"] = {}

        current_config["fallback_responses"][response_type] = response
        self.prompt_manager.update_config(current_config)

    def chat(
        self,
        user_query: str,
        session_id: str = None,
        custom_prompt_config: Dict[str, Any] = None,
    ) -> Dict[str, Any]:
        """사용자 쿼리에 대한 RAG 기반 응답을 생성합니다."""
        try:
            # 1. 관련 컨텍스트 검색
            context = self.retrieve_relevant_context(user_query)

            # 2. 응답 생성
            response = self.generate_response(
                user_query,
                context,
                session_id,
                custom_prompt_config=custom_prompt_config,
            )

            # 3. 채팅 엔트리 생성
            chat_entry = {
                "user_query": user_query,
                "context": context,
                "response": response,
                "timestamp": datetime.now().isoformat(),
                "embedding_mode": self.embedding_mode,
                "api_type": self.api_type,
                "prompt_config_used": custom_prompt_config
                or self.prompt_manager.get_config(),
            }

            # 4. 세션 또는 전역 히스토리에 추가
            if session_id:
                self.session_manager.add_chat_entry(session_id, chat_entry)
                session = self.session_manager.get_session(session_id)
                settings = session["settings"] if session else {}
            else:
                self.chat_history.append(chat_entry)
                settings = CHAT_FLOW_MODES[DEFAULT_CHAT_FLOW_MODE]

            return {
                "response": response,
                "context": context,
                "success": True,
                "embedding_mode": self.embedding_mode,
                "api_type": self.api_type,
                "session_id": session_id,
                "chat_flow_mode": settings.get(
                    "chat_flow_mode", DEFAULT_CHAT_FLOW_MODE
                ),
                "prompt_config": custom_prompt_config
                or self.prompt_manager.get_config(),
                "prompt_components": {
                    "system_role": self.prompt_manager.get_config()
                    .get("system", {})
                    .get("role", ""),
                    "context_weight": self.prompt_manager.get_config()
                    .get("context", {})
                    .get("weight", 0.8),
                    "examples_count": len(
                        self.prompt_manager.get_config().get("examples", [])
                    ),
                },
            }

        except Exception as e:
            error_msg = f"채팅 처리 중 오류: {str(e)}"
            print(error_msg)
            return {
                "response": self.prompt_manager.get_fallback_response("error"),
                "context": "",
                "success": False,
                "error": error_msg,
                "prompt_config": custom_prompt_config
                or self.prompt_manager.get_config(),
            }

    def update_system_prompt(self, new_prompt: str):
        """시스템 프롬프트를 업데이트합니다."""
        self.system_prompt = new_prompt

    def get_chat_history(self, session_id: str = None) -> List[Dict[str, Any]]:
        """대화 히스토리를 반환합니다."""
        if session_id:
            return self.session_manager.get_session_history(session_id)
        return self.chat_history

    def clear_chat_history(self, session_id: str = None):
        """대화 히스토리를 초기화합니다."""
        if session_id:
            session = self.session_manager.get_session(session_id)
            if session:
                session["chat_history"] = []
        else:
            self.chat_history = []

    def generate_response_stream(
        self,
        user_query: str,
        context: str,
        session_id: str = None,
        chat_history: List[Dict[str, Any]] = None,
        custom_prompt_config: Dict[str, Any] = None,
    ):
        """컨텍스트를 기반으로 스트리밍 응답을 생성합니다 (generator)."""
        try:
            if session_id:
                session = self.session_manager.get_session(session_id)
                if session:
                    history = session["chat_history"]
                    session_settings = session["settings"]
                    prompt_config = (
                        custom_prompt_config or self.prompt_manager.get_config()
                    )
                    if "conversation" in prompt_config:
                        prompt_config["conversation"].update(
                            {
                                "max_entries": session_settings.get(
                                    "max_history_entries", 5
                                ),
                                "filter_mode": session_settings.get(
                                    "chat_flow_mode", "relevance"
                                ),
                                "summary_length": session_settings.get(
                                    "summary_length", 200
                                ),
                            }
                        )
                else:
                    history = chat_history or []
                    prompt_config = (
                        custom_prompt_config or self.prompt_manager.get_config()
                    )
            else:
                history = chat_history or self.chat_history
                prompt_config = custom_prompt_config or self.prompt_manager.get_config()

            complete_prompt = self.prompt_manager.build_complete_prompt(
                user_query=user_query,
                context=context,
                conversation_history=history,
                custom_config=prompt_config,
            )

            if self.api_type == "google":
                # Gemini 스트리밍
                response = self.model.generate_content(complete_prompt, stream=True)
                for chunk in response:
                    yield chunk.text
            elif self.api_type == "anthropic":
                # Anthropic Claude 스트리밍
                stream = self.client.messages.create(
                    model=self.model_name,
                    max_tokens=MAX_TOKENS_PER_RESPONSE,
                    messages=[{"role": "user", "content": complete_prompt}],
                    stream=True,
                )
                for event in stream:
                    # Claude 3.5 기준: event.type == 'content_block_delta'에 text가 있음
                    if hasattr(event, "delta") and hasattr(event.delta, "text"):
                        yield event.delta.text
                    elif hasattr(event, "text"):
                        yield event.text
        except Exception as e:
            yield f"[스트리밍 오류: {str(e)}]"
