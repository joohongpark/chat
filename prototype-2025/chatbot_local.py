import google.generativeai as genai
import pandas as pd
from data_processor_local import DataProcessorLocal
from config import (
    GOOGLE_API_KEY,
    DEFAULT_SYSTEM_PROMPT,
    SIMILARITY_THRESHOLD,
    MAX_SEARCH_RESULTS,
)
from typing import List, Dict, Any


class RAGChatbotLocal:
    def __init__(self, custom_prompt: str = None):
        # Gemini 설정 (LLM용만)
        genai.configure(api_key=GOOGLE_API_KEY)

        # 로컬 임베딩 데이터 처리기 초기화
        self.data_processor = DataProcessorLocal()

        # 모델 초기화
        self.model = genai.GenerativeModel("gemini-pro")

        # 프롬프트 설정
        self.system_prompt = custom_prompt if custom_prompt else DEFAULT_SYSTEM_PROMPT

        # 대화 히스토리
        self.chat_history = []

    def retrieve_relevant_context(self, query: str) -> str:
        """쿼리와 관련된 컨텍스트를 검색합니다."""
        try:
            # 유사 문서 검색 (로컬 임베딩 사용)
            search_results = self.data_processor.search_similar_documents(
                query=query, n_results=MAX_SEARCH_RESULTS
            )

            if not search_results or not search_results.get("documents"):
                return "관련 컨텍스트를 찾을 수 없습니다."

            # 검색된 문서들을 컨텍스트로 결합
            context_parts = []
            documents = search_results["documents"][0]  # 첫 번째 쿼리 결과
            distances = search_results.get("distances", [[]])[0]

            for i, (doc, distance) in enumerate(zip(documents, distances)):
                # 유사도 임계값 확인 (거리가 작을수록 유사함)
                similarity = 1 - distance  # 거리를 유사도로 변환
                if similarity >= SIMILARITY_THRESHOLD:
                    context_parts.append(f"[문서 {i + 1}]\n{doc}\n")

            if not context_parts:
                return "관련성이 높은 컨텍스트를 찾을 수 없습니다."

            return "\n".join(context_parts)

        except Exception as e:
            print(f"컨텍스트 검색 중 오류: {str(e)}")
            return "컨텍스트 검색 중 오류가 발생했습니다."

    def generate_response(self, user_query: str, context: str) -> str:
        """컨텍스트를 기반으로 응답을 생성합니다."""
        try:
            # 프롬프트 구성
            prompt = f"""
{self.system_prompt}

컨텍스트:
{context}

사용자 질문: {user_query}

위의 컨텍스트를 참고하여 사용자의 질문에 답변해주세요. 
컨텍스트에서 관련 정보를 찾을 수 없다면, 솔직하게 모른다고 말씀해주세요.
"""

            # 응답 생성
            response = self.model.generate_content(prompt)
            return response.text

        except Exception as e:
            print(f"응답 생성 중 오류: {str(e)}")
            return "죄송합니다. 응답 생성 중 오류가 발생했습니다."

    def chat(self, user_query: str) -> Dict[str, Any]:
        """사용자 쿼리에 대한 RAG 기반 응답을 생성합니다."""
        try:
            # 1. 관련 컨텍스트 검색 (로컬 임베딩 사용)
            context = self.retrieve_relevant_context(user_query)

            # 2. 응답 생성
            response = self.generate_response(user_query, context)

            # 3. 대화 히스토리에 추가
            chat_entry = {
                "user_query": user_query,
                "context": context,
                "response": response,
                "timestamp": pd.Timestamp.now().isoformat(),
                "embedding_type": "local",
            }
            self.chat_history.append(chat_entry)

            return {
                "response": response,
                "context": context,
                "success": True,
                "embedding_type": "local",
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

    def add_few_shot_examples(self, examples: List[Dict[str, str]]):
        """Few-shot 예시를 시스템 프롬프트에 추가합니다."""
        few_shot_text = "\n\n예시:\n"
        for i, example in enumerate(examples, 1):
            few_shot_text += f"예시 {i}:\n"
            few_shot_text += f"질문: {example['question']}\n"
            few_shot_text += f"답변: {example['answer']}\n\n"

        self.system_prompt += few_shot_text
