# correction-agreement: 교정 일치도 분석 도구

챗봇이 초급 학습자의 오류 문장을 고친 결과를 말뭉치의 참조 교정과 대조하는 데 쓴 도구다. 논문 3.6.1절과 4.1절, 부록 C에 대응한다.

하는 일은 네 가지다. 검증용 문장을 챗봇에 일괄로 넣어 응답을 모으고, 응답을 참조 교정과 자동으로 대조해 판정 후보를 만들고, 연구자가 후보를 하나씩 판정할 화면을 제공하고, 판정 결과를 집계한다.

## 처리 단계

```mermaid
flowchart TD
    A["검증용 초급 문장 3,186개<br/>(chatbot/scripts에서 분리)"] --> B["일괄 호출<br/>run_batch.py"]
    B --> C[("calls<br/>원응답 저장")]
    C --> D["자동 대조<br/>edit_events.py"]
    K["말뭉치 형태소 주석"] --> D
    D --> E[("edit_cases<br/>사례와 자동 후보")]
    E --> F["문체 층위 교정 분리<br/>flag_ds_layer.py"]
    F --> G["판정 화면<br/>server.py + frontend"]
    G --> H[("judgments<br/>연구자 판정")]
    H --> I["재판정(블라인드)과 정정<br/>apply_*.py"]
    I --> H
    H --> J["집계<br/>final_agreement_analysis.py"]
    J --> R["일치율, 신뢰구간,<br/>등급과 오류 유형별 결과"]
```

## 자동 대조가 하는 일

말뭉치의 교정은 형태소 단위 주석이고, 챗봇의 수정은 "고칠 곳"과 "이렇게 써요"의 글자열 쌍이다. 둘을 견주려면 단위를 맞춰야 한다.

1. **형태소를 어절로 재조합한다.** 같은 어절 안의 여러 형태소 주석을 하나의 표층 교정으로 묶는다. 불규칙 활용, 축약, 관형사형 어미 뒤 띄어쓰기 같은 표층 실현 규칙이 여기에 들어 있다.
2. **챗봇의 수정을 참조 편집과 대응시킨다.** 챗봇이 인용한 구간이 원문에서 한 번만 나타나면 그 구간에 실제로 포함된 참조 어절과 대응시키고, 그렇지 않으면 글자열 유사도로 대응시킨다.
3. **최소 편집으로 비교한다.** 앞뒤의 같은 부분을 떼고 실제로 바뀐 부분만 견준다.

![최소 편집 비교의 예](../docs/figures/minimal-edit.svg)

자동 대조의 결과는 최종 판정이 아니라 판정 후보다(완전일치 후보, 부분일치 후보, 미탐지 후보, 과잉수정 후보, 검토 필요). 정규화한 글자열이 같거나 공백과 앞뒤 문장부호만 다른 경우에 한해 규칙으로 완전 일치를 확정했고, 나머지는 모두 연구자가 판정했다.

재조합과 대응 규칙은 실제 사례에서 결함이 발견될 때마다 고쳤고, 고칠 때마다 회귀 검사를 추가했다. 경위는 [`../docs/judgment-decisions.md`](../docs/judgment-decisions.md)에 날짜순으로 적었다.

```bash
python -m unittest test_edit_events    # 27건
```

## 판정 절차

판정자는 범주를 직접 고르지 않는다. 화면이 묻는 예/아니오 질문에 답하면 범주가 정해지고, 고른 답이 함께 저장된다. 판정 근거를 나중에 다시 확인할 수 있게 하려는 것이다.

말뭉치가 고친 자리(참조 편집이 있는 사례)의 절차는 다음과 같다.

```mermaid
flowchart TD
    S1{"1단계<br/>말뭉치가 고친 오류를 챗봇도<br/>같은 위치나 다른 위치에서 해결했나"}
    S1b{"1-1단계<br/>이 문장만 놓고 봐도<br/>고쳐야 하는 표현인가"}
    S2{"2단계<br/>챗봇이 바꾼 부분이<br/>말뭉치가 바꾼 부분과 같은가"}
    S3{"3단계<br/>챗봇이 고친 뒤에도<br/>고칠 것이 남아 있나"}
    S4{"4단계<br/>챗봇이 고친 결과가<br/>그 자체로 옳고 문맥에 맞나"}

    S1 -->|아니오| S1b
    S1 -->|예| S2
    S1b -->|예| MISS["미탐지"]
    S1b -->|아니오| MISSC["미탐지<br/>(문맥 의존 표시)"]
    S2 -->|예| EXACT["완전 일치"]
    S2 -->|아니오| S3
    S3 -->|예| INC["불완전 수정"]
    S3 -->|아니오| S4
    S4 -->|예| EXPR["표현 선택 차이"]
    S4 -->|아니오| BAD["부적절 수정"]
```

말뭉치가 고치지 않은 자리를 챗봇만 고친 사례는 따로 묻는다.

```mermaid
flowchart TD
    O1{"1단계<br/>학습자의 원래 표현은<br/>고치지 않아도 되나"}
    O2{"2단계<br/>챗봇의 수정이 문장을 어색하게<br/>하거나 뜻을 바꾸었나"}
    O1 -->|"아니오"| U["말뭉치가 빠뜨린 오류<br/>(과잉 수정에서 제외)"]
    O1 -->|예| O2
    O2 -->|예| H["과잉 수정<br/>(부적절한 수정)"]
    O2 -->|아니오| N["과잉 수정<br/>(표현을 바꾼 수정)"]
```

두 가지를 알아 두어야 한다.

- **1-1단계를 둔 이유.** 말뭉치는 글 전체를 보고 교정하지만 챗봇은 문장 하나만 본다. 문장만 놓고는 오류라고 하기 어려운 참조 교정이 있어서, 범주는 미탐지로 두되 표시를 남겨 건수를 따로 보고한다. 일치율의 분모에서 빼지는 않는다.
- **3단계 질문의 한계.** 화면의 3단계 질문에는 판정 기준표의 "수정 방향이 타당한가"라는 조건이 빠져 있었다. 재판정 뒤 이를 확인하고 해당 사례를 전수 재검토해 기준표대로 바로잡았다(`apply_rules_20261017.py`). 코드의 질문 문구는 판정 당시 그대로 두었다.

## 판정 DB

```mermaid
erDiagram
    calls ||--o{ edit_cases : "응답 하나에서 사례 여러 개"
    edit_cases ||--o| judgments : "case_key로 연결"

    calls {
        int id PK
        int sample_no "표본 번호"
        text sentence "문장"
        text condition "rag 또는 standalone"
        text model
        text prompt_version
        text raw_response "챗봇 원응답"
        text rag_examples "함께 넣은 유사 오류 사례"
    }
    edit_cases {
        int id PK
        int call_id FK
        int word_no "어절 번호"
        text source_word "원어절"
        text reference_word "참조 교정"
        text bot_where "챗봇 고칠 곳"
        text bot_fix "챗봇 이렇게 써요"
        text auto_candidate "자동 후보"
        int ds_layer "문체 층위 여부"
    }
    judgments {
        text case_key "w:어절번호 또는 o:고칠곳>수정"
        text final_category "판정 범주"
        text final_subtype "세부 유형"
        text flag "부가 표시"
        text decision_path "고른 답"
        text note "판정 메모"
        text recheck_category "재판정 결과"
    }
```

실제 컬럼 이름은 한국어다(`표본_번호`, `원어절` 등). 위 그림은 읽기 쉽게 옮겨 적은 것이다.

판정을 자동 대조 결과와 다른 테이블에 둔 것이 핵심이다. 파서를 고치면 `edit_cases`는 지우고 다시 만드는데, 판정은 재생성해도 바뀌지 않는 `case_key`로 연결되어 있어 그대로 남는다. 읽기 질의는 모두 둘을 합친 뷰 `cases_view`를 쓴다.

## 파일

| 역할 | 파일 |
|---|---|
| 호출과 저장 | `db.py`, `run_batch.py`, `run_fill_gaps.py`, `seed_*.py`, `prompt_*.json` |
| 자동 대조 | `edit_events.py`, `test_edit_events.py`, `rebuild_edit_cases.py`, `flag_ds_layer.py`, `build_reference_cache.py`, `verify_parser_fix.py` |
| 판정 | `judgment_db.py`, `server.py`, `auth.py`, `frontend/`, `migrate_judgments.py`, `restore_preliminary_judgments.py` |
| 감사와 정정 | `sample_for_audit.py`, `classify_review_exclusions.py`, `apply_audit_20260830.py`, `apply_annotation_defect_20260904.py`, `apply_rule_fix_20260925.py`, `apply_rules_20261017.py` |
| 집계 | `final_agreement_analysis.py`, `analyze_by_error_type.py`, `detection_metrics.py`, `sentence_level_agreement.py` |
| 조건 간 비교 | `compare_ab.py`, `compare_prompt_versions.py`, `measure_same_learner.py` |
| 점검 | `checks/`, `dashboard.py` |

날짜가 붙은 `apply_*.py`는 판정을 일괄로 고친 작업의 기록이다. 판정을 손으로 고치지 않고 스크립트로 남겨, 무엇을 왜 바꿨는지 다시 확인할 수 있게 했다. 이들이 읽는 목록 파일(csv)은 말뭉치 문장이 들어 있어 싣지 않았다.

## 실행

말뭉치 파일을 저장소 루트의 `data/`에 두고, `chatbot/scripts/stratified_split_written.py`로 검증용 문장을 먼저 만든다. 호출 대상 3,186문장은 이 디렉터리의 `input_sample.parquet`에서 읽는다(분리 결과의 `final_analysis_target.parquet`에 해당하는 표본).

```bash
pip install fastapi uvicorn pandas pyarrow google-genai opensearch-py httpx

# 1. 호출 (검색 서버와 임베딩 서버가 떠 있어야 한다)
GEMINI_API_KEY="..." python run_batch.py --limit 20

# 2. 자동 대조
python rebuild_edit_cases.py && python flag_ds_layer.py && python build_reference_cache.py

# 3. 판정 화면
cd frontend && npm install && npm run build && cd ..
JUDGE_PIN=123456 python -m uvicorn server:app --port 8502

# 4. 집계
python final_agreement_analysis.py
```

`JUDGE_PIN`은 판정 화면의 6자리 접속 번호다. 기본값이 없으며, 설정하지 않으면 서버가 시작되지 않는다. 화면을 하위 경로로 서비스하려면 `BASE_PATH=/eval/ npm run build`처럼 빌드한다.

## 분석 조건

| 조건 | 모델 | 프롬프트 | 검색 | 용도 |
|---|---|---|---|---|
| 본 분석 | gemma-4-31b-it | v1.4 | 사용 | 논문 4.1절의 모든 수치 |
| 대조 | gemma-4-31b-it | v1.4 | 사용 안 함 | 자동 후보 수준의 짝비교 |
| 보조 | gemma-4-31b-it | v1.6 | 사용 | 프롬프트 개선 시도의 기록 |
| 모델 점검 | 다른 모델 네 종 | v1.4 | 사용 | 문장 44개로 모델 선택 점검(부록 C의 5) |

수작업 판정은 본 분석 조건에만 했다.
