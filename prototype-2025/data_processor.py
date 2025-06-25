import pandas as pd
import chromadb
from chromadb.config import Settings
import google.generativeai as genai
from langchain.text_splitter import RecursiveCharacterTextSplitter
from typing import List, Dict, Any
from config import CHROMA_DB_PATH, EMBEDDING_MODES
from sentence_transformers import SentenceTransformer
import numpy as np
from tqdm import tqdm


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

    def prepare_documents(
        self, df: pd.DataFrame, sheet_name: str = None
    ) -> List[Dict[str, Any]]:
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

            # 시트네임을 메타데이터에 추가
            if sheet_name:
                metadata["sheet_name"] = sheet_name

            # 텍스트 분할
            chunks = self.text_splitter.split_text(row_text)

            for i, chunk in enumerate(chunks):
                documents.append(
                    {
                        "id": f"{sheet_name}_{idx}_{i}" if sheet_name else f"{idx}_{i}",
                        "text": chunk,
                        "metadata": {**metadata, "row_index": idx, "chunk_index": i},
                    }
                )

        return documents

    def prepare_qa_documents(
        self, df: pd.DataFrame, sheet_name: str = None
    ) -> List[Dict[str, Any]]:
        """Q&A 형태의 데이터프레임을 문서 형태로 변환합니다."""
        documents = []

        for idx, row in df.iterrows():
            # Question과 Answer를 분리하여 처리
            question = (
                str(row.get("Question", ""))
                if pd.notna(row.get("Question", ""))
                else ""
            )
            answer = (
                str(row.get("Answer", "")) if pd.notna(row.get("Answer", "")) else ""
            )

            # 기타 메타데이터 수집
            metadata = {}
            for col in df.columns:
                if col not in ["Question", "Answer"]:
                    value = str(row[col]) if pd.notna(row[col]) else ""
                    if value:
                        metadata[col] = value

            # 시트네임을 메타데이터에 추가
            if sheet_name:
                metadata["sheet_name"] = sheet_name

            # Question이 있으면 Question을 문서로 추가
            if question:
                documents.append(
                    {
                        "id": f"q_{sheet_name}_{idx}" if sheet_name else f"q_{idx}",
                        "text": question,
                        "metadata": {
                            **metadata,
                            "type": "question",
                            "row_index": idx,
                            "answer": answer,
                        },
                    }
                )

            # Answer가 있으면 Answer를 문서로 추가 (텍스트 분할)
            if answer:
                chunks = self.text_splitter.split_text(answer)
                for i, chunk in enumerate(chunks):
                    documents.append(
                        {
                            "id": f"a_{sheet_name}_{idx}_{i}"
                            if sheet_name
                            else f"a_{idx}_{i}",
                            "text": chunk,
                            "metadata": {
                                **metadata,
                                "type": "answer",
                                "row_index": idx,
                                "chunk_index": i,
                                "question": question,
                            },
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

        print(f"📊 {len(texts)}개 텍스트의 API 임베딩을 생성중...")

        for text in tqdm(texts, desc="API 임베딩 생성 중"):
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

        print("✅ API 임베딩 생성 완료!")
        return embeddings

    def add_documents_to_vectordb(self, documents: List[Dict[str, Any]]):
        """문서들을 벡터 데이터베이스에 추가합니다."""
        texts = [doc["text"] for doc in documents]
        ids = [doc["id"] for doc in documents]
        metadatas = [doc["metadata"] for doc in documents]

        # 임베딩 생성
        embeddings = self.get_embeddings(texts)

        # Chroma에 추가
        for i, (doc_id, text, embedding, metadata) in enumerate(
            tqdm(
                zip(ids, texts, embeddings, metadatas),
                total=len(documents),
                desc="Chroma 저장 중",
            )
        ):
            self.collection.add(
                ids=[doc_id],
                documents=[text],
                embeddings=[embedding],
                metadatas=[metadata],
            )

    def process_excel_file(self, file_path: str, sheet_name: str = None) -> str:
        """엑셀 파일을 처리하여 벡터 데이터베이스에 저장합니다."""
        try:
            all_documents = []

            if sheet_name:
                # 특정 시트만 처리
                df = pd.read_excel(file_path, sheet_name=sheet_name)
                if "Question" in df.columns and "Answer" in df.columns:
                    print(
                        f"📝 {sheet_name} 시트를 Q&A 형태 데이터로 인식하여 처리합니다."
                    )
                    documents = self.prepare_qa_documents(df, sheet_name)
                else:
                    print(f"📄 {sheet_name} 시트를 일반 데이터로 인식하여 처리합니다.")
                    documents = self.prepare_documents(df, sheet_name)
                all_documents.extend(documents)
            else:
                # 모든 시트 처리
                excel_file = pd.ExcelFile(file_path)
                total_sheets = len(excel_file.sheet_names)

                print(f"📚 총 {total_sheets}개 시트를 처리합니다.")

                for i, sheet in enumerate(excel_file.sheet_names, 1):
                    print(f"📖 [{i}/{total_sheets}] {sheet} 시트 처리 중...")

                    df = pd.read_excel(file_path, sheet_name=sheet)

                    # Q&A 형태인지 확인 (Question, Answer 컬럼이 있는지)
                    if "Question" in df.columns and "Answer" in df.columns:
                        print(f"  📝 Q&A 형태 데이터로 인식하여 처리합니다.")
                        documents = self.prepare_qa_documents(df, sheet)
                    else:
                        print(f"  📄 일반 데이터로 인식하여 처리합니다.")
                        documents = self.prepare_documents(df, sheet)

                    all_documents.extend(documents)
                    print(f"  ✅ {sheet} 시트에서 {len(documents)}개 문서 생성")

            # 벡터 데이터베이스에 추가
            self.add_documents_to_vectordb(all_documents)

            mode_name = EMBEDDING_MODES[self.embedding_mode]["name"]
            return f"✅ 성공적으로 {len(all_documents)}개의 문서를 처리했습니다. ({mode_name} 사용)"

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
