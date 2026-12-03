# chatbot: 말뭉치 탐색과 챗봇 프로토타입

학습자 오류 말뭉치에서 "비슷한 오류"를 어떻게 찾을지 실험한 노트북, 검색 인덱스를 만드는 스크립트, 그리고 그 검색을 붙인 쓰기 피드백 챗봇 서버다. 논문 3.2절(쓰기 피드백 챗봇의 구성)에 대응한다.

실험 플랫폼([`../study-platform/`](../study-platform/))과 교정 일치도 분석([`../correction-agreement/`](../correction-agreement/))은 여기의 `app/rag.py`와 `app/프롬프트.json`을 그대로 쓴다. 세 곳의 피드백이 같은 검색, 같은 프롬프트에서 나오게 하기 위해서다.

## 구성

| 경로 | 내용 |
|---|---|
| `app/app.py` | FastAPI 챗봇 서버. 로그인, 대화, 관리자 화면 |
| `app/rag.py` | 키워드 검색과 벡터 검색, 오류 주석을 자연어로 바꾸는 포매팅 |
| `app/db.py` | 대화 기록 저장(SQLite) |
| `app/프롬프트.json` | 프롬프트 v1.4와 디코딩 설정 |
| `app/static/` | 학습자 화면과 관리자 화면 |
| `notebooks/` | 검색 방식 실험(가설 1~4), 임베딩 파인튜닝 설계(가설 5), 인덱스 구축, 표본 추출 설계. 출력은 지웠다 |
| `scripts/` | 검증용 문장 분리, 인덱스 재구축, 전문가 검토 사례 후보 일괄 실행 |
| `system.drawio` | 초기 구조도(draw.io) |
| `CLAUDE.md` | 말뭉치 컬럼과 인덱스 스키마 메모 |

## 한 번의 피드백이 만들어지는 순서

```mermaid
sequenceDiagram
    autonumber
    actor L as 학습자
    participant A as 챗봇 서버 (app.py)
    participant R as 검색 (rag.py)
    participant E as 임베딩 서버 (KURE-v1)
    participant O as OpenSearch
    participant M as 언어모델 (gemma-4-31b-it)

    L->>A: 문장 입력
    A->>R: get_rag_examples(문장)
    R->>O: 키워드 검색 (BM25, 상위 10건)
    R->>E: 문장 임베딩 요청
    E-->>R: 1024차원 벡터
    R->>O: 벡터 검색 (kNN, 상위 10건)
    Note over R,O: 두 검색 모두 in_rag=true만 대상<br/>(검증용 문장은 검색되지 않는다)
    O-->>R: 후보 사례
    R-->>A: 오류 주석이 있는 사례 최대 3건을<br/>자연어로 바꾼 글
    A->>M: 시스템 프롬프트 + 문장 + 유사 오류 사례
    M-->>A: 고칠 곳, 이렇게 써요, 예시, 다시 써요
    A-->>L: 피드백 표시, 대화 저장
```

검색 서버나 임베딩 서버에 연결하지 못하면 유사 오류 사례 없이 응답한다. 서비스가 멈추지 않게 하려는 설계다.

## 검색 방식을 정하기까지

노트북은 "비슷한 문장"이 아니라 "비슷한 오류"를 찾는 방법을 차례로 시험한 기록이다.

| 노트북 | 시험한 것 | 알게 된 것 |
|---|---|---|
| 가설 1 | 키워드, 벡터, 둘을 합친 검색 비교 | 비슷한 문장은 찾지만 비슷한 오류는 잘 못 찾는다 |
| 가설 2 | 형태소 N-gram 가중치 유사도 | 문장 유사도는 좋아지나 한계는 같다 |
| 가설 3 | 오류 주석(위치, 양상, 층위)과 교정 쌍으로 직접 검색 | 오류 유형을 알면 정밀도가 매우 높다 |
| 가설 4 | 언어모델이 먼저 오류를 진단하고 말뭉치를 검색 | 진단 결과를 피드백 생성에 쓸 수 있다 |
| 가설 5 | 오류 유형이 같은 문장이 가깝게 놓이도록 임베딩 모델을 추가 학습(LoRA, 대조 학습) | 설계와 평가 자료 구축까지 하고 학습은 하지 않았다 |
| 벤치마크 설계, 샘플 추출 | 평가용 문장을 어떻게 뽑을지 | 검증용 문장을 검색 대상에서 미리 떼어 두는 설계로 이어졌다 |

시행착오의 경위와 채택한 구조의 근거는 [`../docs/retrieval-design.md`](../docs/retrieval-design.md)에 적었다.

## 검증용 문장을 검색에서 떼어 낸 방법

교정 일치도 분석에서 챗봇에 넣을 문장이 검색 결과로 다시 나오면, 챗봇이 정답을 보고 답하는 셈이 된다. 그래서 인덱스를 만들기 전에 문장을 나눴다.

```mermaid
flowchart LR
    C["문어 자료의 오류 주석 문장<br/>47,905개"] --> S{"층화 추출<br/>오류 유형 조합 × 한국어 등급<br/>시드 42"}
    S -->|20%| V["검증용 9,579개<br/>in_rag = false"]
    S -->|80%| G["검색 참조용 38,326개<br/>in_rag = true"]
    V --> T["초급(1, 2급)이고<br/>오류 어절 1~2개인 문장<br/>3,186개"]
    T --> CA["교정 일치도 분석 대상<br/>(correction-agreement)"]
    G --> IDX[("인덱스 korean_test_0807")]
```

- `scripts/stratified_split_written.py`: 위 분리를 수행하고 결과를 `data/`에 parquet으로 쓴다.
- `scripts/build_index_0807.py`: 기존 인덱스를 복사한 뒤 `in_rag` 필드를 채운다.
- `scripts/update_in_rag_0807.py`: `in_rag` 갱신 단계만 다시 실행한다.

## 실행

말뭉치 파일을 저장소 루트의 `data/`에 둔다([`../data/README.md`](../data/README.md)).

```bash
pip install fastapi uvicorn google-genai opensearch-py httpx pandas pyarrow kiwipiepy

export GEMINI_API_KEY="..."            # 생성 모델 호출
export ADMIN_PASSWORD="..."            # 관리자 화면
export APP_PASSWORD="..."              # 없으면 로그인 없이 동작
export OPENSEARCH_HOST="localhost"     # 기본값 localhost:9200
export EMBED_SERVER_URL="http://127.0.0.1:8700"   # KURE-v1 임베딩 서버(OpenAI /v1/embeddings 형식)

cd app && uvicorn app:app --port 8000
```

인덱스를 처음 만들 때는 `notebooks/인덱스 구축.ipynb`를 먼저 돌린다. 노트북에 남아 있는 서버 주소는 당시 내부 주소이므로 자기 환경에 맞게 바꿔야 한다.

## 프롬프트 판본

| 판본 | 달라진 점 | 쓰인 곳 |
|---|---|---|
| 1.0 ~ 2.0 | 초기 시험(2026-02) | 프로토타입 |
| v1.4 | 문장당 핵심 오류 최대 2개, 문법 용어 금지, 확신 없으면 수정하지 않음 | 논문의 세 분석 모두 |
| v1.5, v1.6 | v1.4의 과잉 지적을 줄이려는 시험판 | 보조 비교만(`../correction-agreement/prompt_v1.*.json`) |

본 분석에 v1.6이 아니라 v1.4를 쓴 이유는 [`../docs/evaluation-design.md`](../docs/evaluation-design.md)에 적었다.
