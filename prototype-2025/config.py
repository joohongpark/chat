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
        "model": "./KURE-v1",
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

# 세션 관리 설정
DEFAULT_SESSION_TIMEOUT_HOURS = 24  # 세션 만료 시간 (시간)
MAX_SESSIONS_PER_USER = 10  # 사용자당 최대 세션 수

# 채팅 흐름 방식 설정
CHAT_FLOW_MODES = {
    "relevance": {
        "name": "관련성 기반",
        "description": "현재 질문과 관련성이 높은 이전 대화만 참조",
        "max_history_entries": 5,
        "relevance_threshold": 0.3,
    },
    "summary": {
        "name": "요약 기반",
        "description": "이전 대화를 요약하여 참조",
        "max_history_entries": 10,
        "summary_length": 200,
    },
    "hybrid": {
        "name": "하이브리드",
        "description": "관련성 기반 + 요약 기반 조합",
        "max_history_entries": 7,
        "relevance_threshold": 0.3,
        "summary_length": 150,
    },
}

DEFAULT_CHAT_FLOW_MODE = "relevance"

# 토큰 제한 설정
MAX_TOKENS_PER_REQUEST = 3000  # 요청당 최대 토큰 수
MAX_TOKENS_PER_RESPONSE = 1000  # 응답당 최대 토큰 수
