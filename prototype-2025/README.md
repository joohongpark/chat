> 2025년 6월부터 8월까지 만든 초기 프로토타입이다. 논문에 쓰인 챗봇은 [`../chatbot/`](../chatbot/)에 있으며, 이 디렉터리는 임베딩 모델과 검색 방식을 처음 시험한 기록으로 남겨 둔다. 아래는 당시의 README 그대로다.

# RAG 챗봇 (Gemini + Chroma)

엑셀 데이터를 기반으로 한 RAG(Retrieval-Augmented Generation) 챗봇입니다. Google의 Gemini LLM과 Chroma 벡터 데이터베이스를 사용합니다.

## 🚀 주요 기능

- **엑셀 데이터 기반 RAG**: 엑셀 파일을 업로드하여 챗봇의 지식 베이스로 활용
- **Gemini LLM 통합**: Google의 최신 Gemini 모델 사용 (비용 효율적)
- **벡터 검색**: Chroma를 사용한 의미 기반 검색
- **커스텀 프롬프트**: 시스템 프롬프트 커스터마이징 가능
- **Few-shot 학습**: 예시를 통한 응답 스타일 학습
- **Streamlit 웹 인터페이스**: 직관적이고 사용하기 쉬운 웹 UI

## 📋 요구사항

- Python 3.8+
- Google API Key (Gemini API 사용)
- 가상환경 (venv 권장)

## 🛠️ 설치 및 실행

### 1. 패키지 설치
```bash
pip install -r requirements.txt
```

### 2. Google API Key 준비
1. [Google AI Studio](https://makersuite.google.com/app/apikey)에서 API Key 발급
2. 웹 앱의 사이드바에서 API Key 입력

### 3. 웹 앱 실행
```bash
streamlit run app.py
```

## 📖 사용법

### 1. 초기 설정
1. **API Key 입력**: 사이드바에서 Google API Key 입력
2. **데이터 업로드**: 엑셀 파일(.xlsx, .xls) 업로드 후 "데이터 처리" 버튼 클릭

### 2. 프롬프트 엔지니어링
- **커스텀 프롬프트**: 챗봇의 응답 스타일 조정
- **Few-shot 예시**: 질문-답변 예시를 통해 응답 패턴 학습

### 3. 챗봇 사용
1. "챗봇 설정 적용" 버튼 클릭하여 초기화
2. 채팅창에서 자유롭게 질문

## 📂 프로젝트 구조

```
├── app.py              # Streamlit 웹 앱 메인 파일
├── chatbot.py          # RAG 챗봇 핵심 로직
├── data_processor.py   # 엑셀 데이터 처리 및 벡터화
├── config.py          # 설정 파일
├── requirements.txt   # Python 패키지 의존성
└── README.md         # 프로젝트 설명서
```

## ⚙️ 주요 설정

### config.py에서 수정 가능한 설정들:

- `SIMILARITY_THRESHOLD`: 검색 유사도 임계값 (기본값: 0.7)
- `MAX_SEARCH_RESULTS`: 최대 검색 결과 수 (기본값: 5)
- `DEFAULT_SYSTEM_PROMPT`: 기본 시스템 프롬프트

## 🔧 커스터마이징

### 1. 프롬프트 엔지니어링
- 시스템 프롬프트를 수정하여 챗봇의 응답 스타일 조정
- Few-shot 예시를 추가하여 특정 응답 패턴 학습

### 2. 데이터 전처리
- `data_processor.py`의 `prepare_documents` 메소드를 수정하여 엑셀 데이터 처리 방식 변경

### 3. 검색 알고리즘
- `chatbot.py`의 `retrieve_relevant_context` 메소드를 수정하여 검색 로직 개선

## 🐛 문제 해결

### 자주 발생하는 오류들:

1. **API Key 오류**: Google API Key가 올바른지 확인
2. **임베딩 생성 오류**: 네트워크 연결 및 API 할당량 확인
3. **엑셀 파일 읽기 오류**: 파일 형식 및 인코딩 확인

### 로그 확인:
- 콘솔에서 상세한 오류 메시지 확인 가능
- Streamlit 앱의 오른쪽 패널에서 컨텍스트 정보 확인

## 📈 성능 최적화

1. **청크 크기 조정**: `data_processor.py`의 `chunk_size` 값 조정
2. **검색 결과 수 조정**: `MAX_SEARCH_RESULTS` 값 조정
3. **유사도 임계값 조정**: `SIMILARITY_THRESHOLD` 값 조정

## 🤝 기여하기

1. 이슈 또는 개선사항 제안
2. Pull Request 생성
3. 코드 리뷰 및 테스트

---

**참고**: 이 프로젝트는 프로토타입 용도로 개발되었습니다. 실제 운영 환경에서 사용하기 전에 보안, 성능, 확장성을 추가로 검토해주세요. 