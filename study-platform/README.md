# 학습자 실험 플랫폼 (study_platform)

석사논문 학습자 실험(쓰기 효능감, 단일집단 사전-사후)을 위한 통합 플랫폼.
동의 → 배경 정보 + 사전 설문 → 쓰기 활동 3회(초고 → 챗봇 피드백 → 자유 질문 → 고쳐 쓰기)
→ 사후 설문의 참여자 여정과 관리자 대시보드(`/admin`)를 하나의 링크로 제공한다.

기존 `error-analysis/chatbot/` 리포는 **변경하지 않는다**. `backend/rag.py`와
`backend/프롬프트.json`은 원본의 바이트 동일 복사본이며(피드백 로직 동결),
데이터는 새 DB(`backend/study.db`)에만 쌓인다.

## 실행

```bash
# 1) 프런트엔드 빌드 (소스 수정 시에만)
cd frontend && npm install && npm run build

# 2) 관리자 비밀번호 (최초 1회)
printf '비밀번호' > backend/admin_secret && chmod 600 backend/admin_secret

# 3) 서버 (py_playground venv 사용 — fastapi, google-genai, RAG 의존성 포함)
cd backend
(set -a; source ~/.env; set +a; \
 exec /home/puju/py_playground/.venv/bin/python3 -m uvicorn app:app --host 0.0.0.0 --port 8600)
```

- 참여자: `http://<호스트>:8600/` (리버스 터널로 공개)
- 대시보드: `http://<호스트>:8600/admin`
- RAG는 OpenSearch(172.30.1.82:9200)와 로컬 KURE-v1 모델이 있으면 켜지고, 없으면 빈 예시로 동작(챗봇 원본과 동일한 degrade).

## 자주 바꾸는 것

- 설문 문항: `backend/content/survey.json` (효능감 11문항 확정 — 2026-09-11 학습자 수집 시작으로 동결. 논문 표 3-6, 전문가 설문 부록과 일치. 사전·사후 동일 원칙상 변경 금지)
- 동의서 문구/사례 빈칸: `backend/content/consent.json`
- 쓰기 주제: `backend/content/topics.json`
- 운영 정책(활동 간격, 사후 마감, 모집 열림, 초고 글자 수, 모델명): 대시보드 ⚙️ 설정에서 실시간 변경

## 데이터

- `backend/study.db` — participants(동의 타임스탬프, 배경), surveys, sessions, messages(초고/피드백/질문/수정고 구분)
- 자동 백업: 서버 프로세스가 24시간마다 `backend/backups/`에 생성(최근 14개 유지). 삭제/치환 전에도 자동 백업.
- 내보내기: 대시보드에서 동의 기록/설문/대화 CSV(UTF-8 BOM, 엑셀에서 바로 열림)
- 사례 지급 후: 대시보드 "위험 구역"에서 전화번호 → 참여 코드(P01…) 치환. 전화번호가 담긴 기존 백업도 함께 파기됨.
