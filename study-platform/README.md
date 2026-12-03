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
# 현재 머신: cd ~/study_platform/backend && uv run python -m uvicorn app:app --host 0.0.0.0 --port 8600  (--reload 금지)
```

- 참여자: `http://<호스트>:8600/` (리버스 터널로 공개)
- 대시보드: `http://<호스트>:8600/admin`
- RAG는 OpenSearch(`OPENSEARCH_HOST`, 기본 localhost:9200)와 KURE-v1 임베딩 서버(`EMBED_SERVER_URL`)가 있으면 켜지고, 없으면 빈 예시로 동작(챗봇 원본과 동일한 degrade).

## 자주 바꾸는 것

- 설문 문항: `backend/content/survey.json` (효능감 11문항 확정 — 2026-09-11 학습자 수집 시작으로 동결. 논문 표 3-6, 전문가 설문 부록과 일치. 사전·사후 동일 원칙상 변경 금지)
- 동의서 문구/사례 빈칸: `backend/content/consent.json`
- 쓰기 주제: `backend/content/topics.json`
- 운영 정책(활동 간격, 사후 마감, 모집 열림, 초고 글자 수, 모델명): 대시보드 ⚙️ 설정에서 실시간 변경

## 피드백 생성 (2026-10-06부터 서버 백그라운드)

- 초고가 제출되면 `backend/feedback_worker.py`가 세션당 스레드 하나로 남은 문장을 순서대로 생성해 DB에 기록한다.
  참여자가 화면을 닫거나 연결이 끊겨도 생성은 계속되고, 상류 API가 실패하면 지수 백오프(3, 6, 12, 24, 45초)로
  **포기하지 않고 재시도**한다. 서버 재시작 시 3일 이내 미완료 세션은 자동 재개되고, 더 오래된 것은 참여자가 다시 열 때 재개된다.
- 프런트는 `GET /api/session/{id}`를 2.5초마다 읽어 화면만 갱신한다. `generation.attempts`가 3 이상이면
  "서버가 계속 시도 중, 닫았다 와도 된다"는 안내를 띄운다. 구형 프런트의 `/feedback-next`도 long-poll로 호환된다.
- OpenRouter 라우팅: 모델 엔드포인트 통계(5분 캐시)에서 정상 상태·가동률 90% 이상·p75 지연 6초 이하인 공급자만
  bf16 우선으로 `order`에 넣고, 저하(status<0) 공급자는 `ignore`한다. 연속 실패 시 순서를 회전하고 3회부터는 `sort=latency`.
- 설정 `feedback_timeout_secs`는 API 호출 1회 제한(초)이다. `feedback_budget_secs`는 구 프런트용으로 지금은 쓰지 않는다.
- 운영 서버는 `--reload` 없이 띄운다. reload 모드에서는 파일 저장 순간 재시작되어 생성 중인 작업이 끊긴다(재시작 후 재개되긴 함).

## 데이터

- `backend/study.db` — participants(동의 타임스탬프, 배경), surveys, sessions, messages(초고/피드백/질문/수정고 구분),
  feedback_jobs(세션별 생성 작업 상태: 연속·누적 실패 횟수, 마지막 오류), feedback_attempts(피드백 호출 1회마다 공급자·지연·오류)
- 자동 백업: 서버 프로세스가 24시간마다 `backend/backups/`에 생성(최근 14개 유지). 삭제/치환 전에도 자동 백업.
- 내보내기: 대시보드에서 동의 기록/설문/대화 CSV(UTF-8 BOM, 엑셀에서 바로 열림)
- 사례 지급 후: 대시보드 "위험 구역"에서 전화번호 → 참여 코드(P01…) 치환. 전화번호가 담긴 기존 백업도 함께 파기됨.
