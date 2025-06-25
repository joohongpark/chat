import pandas as pd
import chromadb
from chromadb.config import Settings
import google.generativeai as genai
from langchain.text_splitter import RecursiveCharacterTextSplitter
from typing import List, Dict, Any
from config import CHROMA_DB_PATH, EMBEDDING_MODES
from sentence_transformers import SentenceTransformer
import numpy as np


class DataProcessor:
    def __init__(self, embedding_mode: str = "local", api_key: str = None):
        # 임베딩 모드 설정
        self.embedding_mode = embedding_mode
        self.api_key = api_key

        if embedding_mode not in EMBEDDING_MODES:
            raise ValueError(f"지원하지 않는 임베딩 모드입니다: {embedding_mode}")

        # API 키 설정 (API 모드일 때만)
        if embedding_mode == "api":
            if not api_key:
                raise ValueError("API 임베딩 모드에서는 API 키가 필요합니다.")
            genai.configure(api_key=api_key)
        elif embedding_mode == "local":
            # 로컬 임베딩 모델 초기화
            print("로컬 임베딩 모델을 로딩중...")
            self.embedding_model = SentenceTransformer(
                EMBEDDING_MODES[embedding_mode]["model"]
            )
            print("✅ 임베딩 모델 로딩 완료!")

        # Chroma 클라이언트 초기화
        self.chroma_client = chromadb.PersistentClient(path=CHROMA_DB_PATH)

        # 컬렉션 생성 또는 가져오기 (임베딩 모드별로 다른 컬렉션 사용)
        collection_name = f"rag_documents_{embedding_mode}"
        try:
            self.collection = self.chroma_client.get_collection(name=collection_name)
        except:
            self.collection = self.chroma_client.create_collection(name=collection_name)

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
        """임베딩을 생성합니다."""
        if self.embedding_mode == "local":
            return self._get_embeddings_local(texts)
        elif self.embedding_mode == "api":
            return self._get_embeddings_api(texts)

    def _get_embeddings_local(self, texts: List[str]) -> List[List[float]]:
        """로컬 임베딩 모델을 사용하여 임베딩을 생성합니다."""
        try:
            print(f"📊 {len(texts)}개 텍스트의 로컬 임베딩을 생성중...")

            # sentence-transformers로 임베딩 생성
            embeddings = self.embedding_model.encode(texts, show_progress_bar=True)

            # numpy array를 list로 변환
            embeddings_list = [embedding.tolist() for embedding in embeddings]

            print("✅ 로컬 임베딩 생성 완료!")
            return embeddings_list

        except Exception as e:
            print(f"로컬 임베딩 생성 중 오류: {str(e)}")
            # 오류 시 빈 임베딩으로 대체
            embedding_dim = 384  # paraphrase-multilingual-MiniLM-L12-v2의 차원수
            return [[0.0] * embedding_dim for _ in texts]

    def _get_embeddings_api(self, texts: List[str]) -> List[List[float]]:
        """API를 사용하여 임베딩을 생성합니다."""
        embeddings = []

        for text in texts:
            try:
                result = genai.embed_content(
                    model=EMBEDDING_MODES[self.embedding_mode]["model"],
                    content=text,
                    task_type="retrieval_document",
                )
                embeddings.append(result["embedding"])
            except Exception as e:
                print(f"API 임베딩 생성 중 오류: {str(e)}")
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

            mode_name = EMBEDDING_MODES[self.embedding_mode]["name"]
            return f"✅ 성공적으로 {len(documents)}개의 문서 청크를 처리했습니다. ({mode_name} 사용)"

        except Exception as e:
            return f"처리 중 오류 발생: {str(e)}"

    def search_similar_documents(self, query: str, n_results: int = 5) -> List[Dict]:
        """유사한 문서를 검색합니다."""
        try:
            # 쿼리 임베딩 생성
            if self.embedding_mode == "local":
                query_embedding = self.embedding_model.encode([query])[0].tolist()
            elif self.embedding_mode == "api":
                query_embedding = genai.embed_content(
                    model=EMBEDDING_MODES[self.embedding_mode]["model"],
                    content=query,
                    task_type="retrieval_query",
                )["embedding"]

            # 유사 문서 검색
            results = self.collection.query(
                query_embeddings=[query_embedding], n_results=n_results
            )

            return results

        except Exception as e:
            print(f"검색 중 오류: {str(e)}")
            return []
