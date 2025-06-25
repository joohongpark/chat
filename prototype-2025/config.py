# API 설정
SUPPORTED_APIS = {
    "google": {
        "name": "Google Gemini",
        "model": "gemini-2.0-flash",
        "key_name": "Google API Key",
    },
    "anthropic": {
        "name": "Anthropic Claude",
        "model": "claude-3-5-sonnet-20241022",
        "key_name": "Anthropic API Key",
    },
}

DEFAULT_API = "google"

# 임베딩 모드 설정
EMBEDDING_MODES = {
    "local": {
        "name": "로컬 임베딩",
        "description": "sentence-transformers를 사용한 무료 로컬 임베딩",
        "model": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    },
    "api": {
        "name": "API 임베딩",
        "description": "Google Gemini API를 사용한 고품질 임베딩",
        "model": "models/embedding-001",
    },
}

DEFAULT_EMBEDDING_MODE = "local"

# Chroma DB 설정
CHROMA_DB_PATH = "./chroma_db"

# Streamlit 설정
APP_TITLE = "RAG 챗봇"
APP_DESCRIPTION = "Gemini/Claude와 Chroma를 사용한 RAG 기반 챗봇"

# 파일 업로드 설정
UPLOAD_FOLDER = "./data"
ALLOWED_EXTENSIONS = {".xlsx", ".xls", ".csv"}

# 프롬프트 설정
DEFAULT_SYSTEM_PROMPT = """당신은 도움이 되는 AI 어시스턴트입니다. 
제공된 컨텍스트를 바탕으로 정확하고 유용한 답변을 제공해주세요.
컨텍스트에서 답을 찾을 수 없다면, 모른다고 솔직하게 말씀해주세요."""

# 검색 설정
SIMILARITY_THRESHOLD = 0.7
MAX_SEARCH_RESULTS = 5
