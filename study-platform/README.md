# study-platform: 전문가 검토와 학습자 쓰기 활동 플랫폼

논문의 연구 문제 2(전문가 검토)와 연구 문제 3(학습자 쓰기 활동, 쓰기 효능감)의 자료를 모은 웹 플랫폼이다. 참여 동의부터 사후 설문까지를 링크 하나로 진행하고, 연구자는 관리자 화면에서 진행 상황을 본다. 논문 3.4절, 3.5절에 대응한다.

피드백을 만드는 부분(`backend/rag.py`, `backend/프롬프트.json`)은 [`../chatbot/app/`](../chatbot/app/)의 것을 그대로 가져왔다. 교정 일치도 분석과 같은 챗봇을 학습자에게 제공하기 위해서다.

## 학습자가 거치는 단계

```mermaid
flowchart TD
    REG["등록<br/>(전화번호 입력)"] --> ELIG{"초급 학습자인가"}
    ELIG -->|"한국어 모어 화자,<br/>TOPIK 3급 이상"| OUT["부적격 안내"]
    ELIG -->|예| CONSENT["동의, 배경 정보"]
    CONSENT --> PRE["사전 설문<br/>쓰기 효능감 11문항"]
    PRE --> DRAFT

    subgraph SESSION["쓰기 회기 (3회)"]
        direction LR
        DRAFT["초고 쓰기<br/>5~6문장"] --> FB["문장마다<br/>피드백 생성"] --> REV["다시 쓰기<br/>(피드백은 접어 두고<br/>필요할 때 펼쳐 봄)"]
    end

    REV --> MORE{"3회기를<br/>마쳤나"}
    MORE -->|"아니오: 이틀 뒤부터 다음 회기"| DRAFT
    MORE -->|예| POST["사후 설문<br/>같은 11문항과 사용 경험"]
    POST --> DONE["완주"]
```

- 회기 사이에는 최소 이틀의 간격을 둔다. 세 회기를 한 번에 마치면 사전과 사후의 차이를 쓰기 경험이 쌓인 결과로 보기 어렵기 때문이다.
- 다시 쓴 글에는 피드백을 더 주지 않는다. 남은 오류와 새로 생긴 오류를 피드백 반영의 결과로 분석하기 위해서다.
- 초고는 마침표, 물음표, 느낌표, 줄 바꿈으로 나누어 한 단위씩 챗봇에 넣는다. 같은 회기에서 앞서 넣은 단위와 그 피드백도 함께 넘긴다.
- 한국어가 없는 글은 제출을 막는다(프런트 안내와 백엔드 검증).

전문가 검토는 별도 경로(`/expert`)에서 진행한다. 교원은 피드백 사례 6개를 보고 문법적 적절성, 초급 학습자 이해 가능성, 교육적 활용 가능성 문항에 응답한다. 무기명이며, 사례비 지급용 연락처는 응답과 연결하지 않는다.

## 피드백 생성 경로

학습자 수집 초기에 언어모델 공급자의 장애로 활동이 멈추는 일이 여러 번 있었다. 그래서 생성 책임을 브라우저에서 서버로 옮기고, 실패해도 포기하지 않게 바꿨다.

```mermaid
sequenceDiagram
    autonumber
    actor L as 학습자 브라우저
    participant A as 서버 (app.py)
    participant W as 작업자 스레드 (feedback_worker.py)
    participant D as study.db
    participant P as OpenRouter (기본 경로)
    participant G as Google API (폴백)

    L->>A: 초고 제출
    A->>D: 초고를 문장 단위로 저장
    A->>W: 회기당 스레드 하나 시작
    A-->>L: 접수

    loop 문장마다
        W->>P: 피드백 요청 (정상 공급자 우선 순서)
        alt 응답 성공
            P-->>W: 피드백
        else 실패 또는 시간 초과
            W->>G: 같은 모델로 폴백 요청
            G-->>W: 피드백 또는 실패
        end
        W->>D: 피드백과 시도 기록 저장 (공급자, 지연, 오류)
        Note over W: 실패하면 3, 6, 12, 24, 45초 간격으로<br/>포기하지 않고 다시 시도
    end

    loop 2.5초마다
        L->>A: 회기 상태 조회
        A-->>L: 지금까지 만들어진 피드백
    end
```

- 학습자가 화면을 닫아도 생성은 계속된다. 서버를 다시 시작하면 3일 이내의 미완료 회기를 자동으로 이어 간다.
- 어느 경로로 만들었는지와 실패 이력을 시도마다 남긴다. 장애가 자료에 미친 영향을 나중에 확인하기 위해서다.
- 모델, 프롬프트, 검색, 디코딩 설정은 경로와 관계없이 같다.

장애와 대응의 경위는 [`../docs/operations-log.md`](../docs/operations-log.md)에 날짜순으로 적었다.

## 운영 감시

`watchdog.py`는 서버와 따로 1분마다 실행되는 단일 파일이다. 응답 DB를 읽기 전용으로 열고, 다음을 확인해 휴대 전화로 알림(ntfy)을 보낸다.

| 확인하는 것 | 알리는 때 |
|---|---|
| 서버 응답 | 두 번 연속 실패, 이후 30분마다, 복구 시 |
| 외부에서의 접속 | 로컬은 정상인데 바깥에서 접속이 안 될 때(10분 주기) |
| 피드백 생성 멈춤 | 10분 이상 진행이 없을 때, 지속되면 15분마다 |
| 참여자 진행 | 등록, 완주, 다음 회기 미시작, 사후 설문 미제출 |
| 하루 요약 | 매일 오전 10시 |

알림에는 전화번호를 가려서 넣는다.

## 구성

| 경로 | 내용 |
|---|---|
| `backend/app.py` | API. 참여자 흐름, 전문가 설문, 관리자 기능, 내보내기 |
| `backend/db.py` | 스키마와 운영 설정, 자동 백업 |
| `backend/feedback_worker.py` | 피드백 생성 작업자, 공급자 선택, 재시도 |
| `backend/rag.py`, `backend/프롬프트.json` | 챗봇과 같은 검색과 프롬프트 |
| `backend/content/` | 동의서, 설문 문항, 쓰기 주제, 전문가 설문 내용 |
| `frontend/` | React 화면(참여자, 전문가, 관리자) |
| `watchdog.py` | 운영 감시 |

## 실행

```bash
# 1. 프런트 빌드
cd frontend && npm install && npm run build && cd ..

# 2. 서버
cd backend
export ADMIN_PASSWORD="..."        # 관리자 화면 비밀번호
export OPENROUTER_API_KEY="..."    # 기본 생성 경로
export GEMINI_API_KEY="..."        # 폴백 경로
export OPENSEARCH_HOST="localhost"
export EMBED_SERVER_URL="http://127.0.0.1:8700"
python -m uvicorn app:app --port 8600      # --reload는 쓰지 않는다

# 3. 감시(선택)
NTFY_TOPIC="..." WATCHDOG_EXT_URL="https://<공개 주소>/api/health" python ../watchdog.py
```

- 참여자 화면은 `/`, 전문가 설문은 `/expert`, 관리자 화면은 `/admin`이다.
- 검색 서버나 임베딩 서버가 없으면 유사 오류 사례 없이 동작한다.
- `--reload`로 띄우면 파일을 저장하는 순간 서버가 다시 시작되어 생성 중인 작업이 끊긴다.

## 내용을 바꾸는 곳

| 바꿀 것 | 위치 |
|---|---|
| 설문 문항 | `backend/content/survey.json` (사전과 사후에 같은 문항을 쓰므로 수집 시작 뒤에는 바꾸지 않았다) |
| 동의서 문구 | `backend/content/consent.json` (연락처는 자리표시자로 바꿔 두었다) |
| 쓰기 주제 | `backend/content/topics.json` |
| 회기 간격, 사후 설문 마감, 모집 여부, 초고 최소 글자 수, 모델 | 관리자 화면의 설정 |

## 자료

응답은 `backend/study.db`에 쌓이며 저장소에는 싣지 않는다.

| 테이블 | 내용 |
|---|---|
| `participants` | 동의 시각, 배경 정보 |
| `surveys` | 사전, 사후 설문 응답 |
| `sessions`, `messages` | 회기와 그 안의 초고, 피드백, 다시 쓴 글 |
| `feedback_jobs`, `feedback_attempts` | 생성 작업 상태와 호출마다의 공급자, 지연, 오류 |

서버는 24시간마다 DB를 백업하고(최근 14개 유지), 삭제나 치환 전에도 백업한다. 사례비를 지급한 뒤에는 관리자 화면에서 전화번호를 참여 코드로 바꾸며, 이때 전화번호가 든 기존 백업도 함께 지운다.
