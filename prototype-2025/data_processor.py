import pandas as pd
import chromadb
from chromadb.config import Settings
import google.generativeai as genai
from langchain.text_splitter import RecursiveCharacterTextSplitter
import uuid
import os
from typing import List, Dict, Any
from config import GOOGLE_API_KEY, CHROMA_DB_PATH


class DataProcessor:
    def __init__(self):
        # Gemini 설정
        genai.configure(api_key=GOOGLE_API_KEY)

        # Chroma 클라이언트 초기화
        self.chroma_client = chromadb.PersistentClient(path=CHROMA_DB_PATH)

        # 컬렉션 생성 또는 가져오기
        try:
            self.collection = self.chroma_client.get_collection(name="rag_documents")
        except:
            self.collection = self.chroma_client.create_collection(name="rag_documents")

        # 텍스트 분할기 초기화
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            length_function=len,
        )

    def load_excel_data(self, file_path: str) -> pd.DataFrame:
        """엑셀 파일을 로드합니다."""
        try:
            df = pd.read_excel(file_path)
            return df
        except Exception as e:
            raise ValueError(f"엑셀 파일 로드 중 오류 발생: {str(e)}")

    def prepare_documents(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """데이터프레임을 문서 형태로 변환합니다."""
        documents = []

        for idx, row in df.iterrows():
            # 행의 모든 데이터를 텍스트로 결합
            row_text = ""
            metadata = {}

            for col in df.columns:
                value = str(row[col]) if pd.notna(row[col]) else ""
                if value:
                    row_text += f"{col}: {value}\n"
                    metadata[col] = value

            # 텍스트 분할
            chunks = self.text_splitter.split_text(row_text)

            for i, chunk in enumerate(chunks):
                documents.append(
                    {
                        "id": f"{idx}_{i}",
                        "text": chunk,
                        "metadata": {**metadata, "row_index": idx, "chunk_index": i},
                    }
                )

        return documents

    def get_embeddings(self, texts: List[str]) -> List[List[float]]:
        """Gemini를 사용하여 임베딩을 생성합니다."""
        embeddings = []

        for text in texts:
            try:
                result = genai.embed_content(
                    model="models/embedding-001",
                    content=text,
                    task_type="retrieval_document",
                )
                embeddings.append(result["embedding"])
            except Exception as e:
                print(f"임베딩 생성 중 오류: {str(e)}")
                # 오류 시 빈 임베딩으로 대체
                embeddings.append([0.0] * 768)  # embedding-001의 차원수

        return embeddings

    def add_documents_to_vectordb(self, documents: List[Dict[str, Any]]):
        """문서들을 벡터 데이터베이스에 추가합니다."""
        texts = [doc["text"] for doc in documents]
        ids = [doc["id"] for doc in documents]
        metadatas = [doc["metadata"] for doc in documents]

        # 임베딩 생성
        embeddings = self.get_embeddings(texts)

        # Chroma에 추가
        self.collection.add(
            embeddings=embeddings, documents=texts, metadatas=metadatas, ids=ids
        )

    def process_excel_file(self, file_path: str) -> str:
        """엑셀 파일을 처리하여 벡터 데이터베이스에 저장합니다."""
        try:
            # 엑셀 파일 로드
            df = self.load_excel_data(file_path)

            # 문서 준비
            documents = self.prepare_documents(df)

            # 벡터 데이터베이스에 추가
            self.add_documents_to_vectordb(documents)

            return f"성공적으로 {len(documents)}개의 문서 청크를 처리했습니다."

        except Exception as e:
            return f"처리 중 오류 발생: {str(e)}"

    def search_similar_documents(self, query: str, n_results: int = 5) -> List[Dict]:
        """유사한 문서를 검색합니다."""
        try:
            # 쿼리 임베딩 생성
            query_embedding = genai.embed_content(
                model="models/embedding-001", content=query, task_type="retrieval_query"
            )["embedding"]

            # 유사 문서 검색
            results = self.collection.query(
                query_embeddings=[query_embedding], n_results=n_results
            )

            return results

        except Exception as e:
            print(f"검색 중 오류: {str(e)}")
            return []
