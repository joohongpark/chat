import google.generativeai as genai
import anthropic
import pandas as pd
from data_processor import DataProcessor
from config import (
    SUPPORTED_APIS,
    DEFAULT_API,
    EMBEDDING_MODES,
    DEFAULT_EMBEDDING_MODE,
    DEFAULT_SYSTEM_PROMPT,
    SIMILARITY_THRESHOLD,
    MAX_SEARCH_RESULTS,
)
from typing import List, Dict, Any


class RAGChatbot:
    def __init__(
        self,
        api_type: str = DEFAULT_API,
        api_key: str = None,
        embedding_mode: str = DEFAULT_EMBEDDING_MODE,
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

        # 프롬프트 설정
        self.system_prompt = DEFAULT_SYSTEM_PROMPT

        # 대화 히스토리
        self.chat_history = []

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

    def generate_response(self, user_query: str, context: str) -> str:
        """컨텍스트를 기반으로 응답을 생성합니다."""
        print(context)
        try:
            # 프롬프트 구성
            prompt = f"""
{self.system_prompt}

컨텍스트:
{context}

사용자 질문: {user_query}

당신은 다짐, 다짐매니저 운영팀의 친절한 채팅 상담사입니다.
제공된 컨텍스트에 사용자 질문과 유사한 내용이 있고, 답변은 질문에 대한 내용을 참고하여 작성해주세요.
컨텍스트에 없는 내용은 솔직하게 모른다고 말씀해주세요. 사용자가 물어보지 않은 내용은 말씀하지 마세요.
"""

            # API 타입에 따라 응답 생성
            if self.api_type == "google":
                response = self.model.generate_content(prompt)
                return response.text
            elif self.api_type == "anthropic":
                response = self.client.messages.create(
                    model=self.model_name,
                    max_tokens=1000,
                    messages=[{"role": "user", "content": prompt}],
                )
                return response.content[0].text

        except Exception as e:
            print(f"응답 생성 중 오류: {str(e)}")
            return "죄송합니다. 응답 생성 중 오류가 발생했습니다."

    def chat(self, user_query: str) -> Dict[str, Any]:
        """사용자 쿼리에 대한 RAG 기반 응답을 생성합니다."""
        try:
            # 1. 관련 컨텍스트 검색
            context = self.retrieve_relevant_context(user_query)

            # 2. 응답 생성
            response = self.generate_response(user_query, context)

            # 3. 대화 히스토리에 추가
            chat_entry = {
                "user_query": user_query,
                "context": context,
                "response": response,
                "timestamp": pd.Timestamp.now().isoformat(),
                "embedding_mode": self.embedding_mode,
                "api_type": self.api_type,
            }
            self.chat_history.append(chat_entry)

            return {
                "response": response,
                "context": context,
                "success": True,
                "embedding_mode": self.embedding_mode,
                "api_type": self.api_type,
            }

        except Exception as e:
            error_msg = f"채팅 처리 중 오류: {str(e)}"
            print(error_msg)
            return {
                "response": "죄송합니다. 처리 중 오류가 발생했습니다.",
                "context": "",
                "success": False,
                "error": error_msg,
            }

    def update_system_prompt(self, new_prompt: str):
        """시스템 프롬프트를 업데이트합니다."""
        self.system_prompt = new_prompt

    def get_chat_history(self) -> List[Dict[str, Any]]:
        """대화 히스토리를 반환합니다."""
        return self.chat_history

    def clear_chat_history(self):
        """대화 히스토리를 초기화합니다."""
        self.chat_history = []
