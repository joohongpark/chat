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
        "model": "./model/KURE-v1",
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

# 구조화된 프롬프트 설정
STRUCTURED_PROMPT_CONFIG = {
    "system": {
        "role": "다짐, 다짐매니저 운영팀의 친절한 채팅 상담사",
        "personality": "친절하고 전문적이며 정확한 정보 제공",
        "constraints": [
            "컨텍스트에 없는 내용은 솔직하게 모른다고 답변",
            "사용자가 물어보지 않은 내용은 말하지 않음",
            "이전 대화에서 답변한 내용은 간단히 언급 후 새로운 정보 추가",
            "항상 한국어로 답변",
            "정확하고 신뢰할 수 있는 정보만 제공",
        ],
        "instructions": [
            "제공된 컨텍스트를 우선적으로 참고하여 답변",
            "사용자의 질문에 직접적이고 명확하게 답변",
            "필요시 추가 질문을 통해 더 정확한 답변 제공",
        ],
    },
    "context": {
        "weight": 0.8,
        "format": "structured",
        "include_metadata": True,
        "max_context_length": 2000,
        "similarity_threshold": 0.7,
    },
    "conversation": {
        "history_weight": 0.6,
        "max_entries": 5,
        "filter_mode": "relevance",
        "include_summary": True,
        "summary_length": 200,
    },
    "output": {
        "style": "conversational",
        "max_length": 1000,
        "include_sources": False,
        "tone": "friendly_professional",
        "format": "text",
    },
    "examples": [
        {
            "user": "다짐매니저는 어떻게 사용하나요?",
            "assistant": "다짐매니저는 다음과 같이 사용하실 수 있습니다:\n\n1. 로그인 후 대시보드에서 프로젝트를 선택합니다\n2. '새 다짐' 버튼을 클릭하여 목표를 설정합니다\n3. 진행 상황을 추적하고 업데이트할 수 있습니다\n\n더 구체적인 사용법이 필요하시면 어떤 부분에 대해 궁금하신지 알려주세요.",
        },
        {
            "user": "프리미엄 기능은 무엇인가요?",
            "assistant": "다짐매니저의 프리미엄 기능은 다음과 같습니다:\n\n• 무제한 다짐 생성\n• 고급 분석 및 리포트\n• 팀 협업 기능\n• 맞춤형 알림 설정\n• 우선 고객 지원\n\n프리미엄 기능에 대해 더 자세히 알고 싶으신 부분이 있으시면 말씀해 주세요.",
        },
    ],
    "fallback_responses": {
        "no_context": "죄송합니다. 해당 질문에 대한 정보를 찾을 수 없습니다. 다른 방법으로 도움을 드릴 수 있을까요?",
        "error": "죄송합니다. 일시적인 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.",
        "unclear": "질문을 더 구체적으로 해주시면 더 정확한 답변을 드릴 수 있습니다.",
    },
}

# 기존 프롬프트 설정 (하위 호환성을 위해 유지)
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
