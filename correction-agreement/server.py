"""교정 일치도 배치 모니터링 API + 프론트엔드 서빙 (Streamlit 대체).

results.db를 읽기 전용으로 조회한다 — 쓰기는 run_batch.py만 담당.
빌드된 프론트엔드(frontend/dist)를 같은 포트에서 정적 서빙하고, /api/* 만 API 라우트로 처리한다.

실행:
    uvicorn server:app --host 0.0.0.0 --port 8502
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

import auth
import detection_metrics
import judgment_db

HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "results.db"
FRONTEND_DIST = HERE / "frontend" / "dist"

PRICE_TABLE = {
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemma-4-31b-it": (0.0, 0.0),
}
GENERIC_PROMPT_VERSION = "generic"

PROMPT_CHANGELOG = {
    "v1.4": "기존 프로덕션 프롬프트(변경 없음).",
    "v1.5": (
        "v1.4 대비 변경점: RAG 예시에 나타난 오류 패턴을 모델이 참고만 하고 자기 문장에 실제로 "
        "적용하지 않는 사례가 관찰되어, [유사 사례 활용 규칙]과 [출력 안정성 규칙] 체크리스트에 "
        "\"유사 사례에 나타난 패턴이 현재 문장에도 나타나는지 대조 확인하라\"는 지시를 추가했다."
    ),
    GENERIC_PROMPT_VERSION: (
        "범용 조건: 시스템 프롬프트 없이, 사용자 메시지 하나로만 구성. TOPIK 1급 맞춤 설계(최대 2개 "
        "오류, 문법 용어 금지, 4단계 고정 포맷, 예시 문체 규칙 등)를 전부 배제하고, "
        "\"다음 한국어 문장에서 틀리거나 어색한 부분이 있으면 고쳐 주세요. 어떤 부분을 어떻게 고쳤는지도 "
        "간단히 알려주세요\"라는 최소 지시만 준다. RAG 예시도 사용하지 않는다. decoding 파라미터도 "
        "지정하지 않아 Gemini 기본값(temperature=1.0)이 적용된다. "
        "실제 사용자가 시스템 프롬프트 없이 챗봇에 문장을 붙여넣는 상황을 재현하기 위한 조건이다."
    ),
}


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def price_for(model: str) -> tuple[float, float]:
    return PRICE_TABLE.get(model, (0.30, 2.50))


app = FastAPI()

# 인증 없이 열어 두는 경로 — 로그인 자체와 상태 확인만.
PUBLIC_API = {"/api/auth/login", "/api/auth/status", "/api/auth/logout"}


@app.middleware("http")
async def require_auth(request: Request, call_next):
    """모든 /api 응답을 인증 뒤로 숨긴다.

    프론트엔드 셸(HTML, JS, CSS)은 그대로 서빙한다 — 데이터가 전혀 담겨 있지 않고,
    번호 입력 화면을 띄우려면 먼저 내려가야 하기 때문이다. 실제 자료는 모두 /api로만
    나가므로 번호를 모르면 아무것도 볼 수 없다.
    """
    path = request.url.path
    if path.startswith("/api") and path not in PUBLIC_API:
        if not auth.token_valid(request.cookies.get(auth.COOKIE_NAME)):
            return JSONResponse({"error": "인증이 필요합니다."}, status_code=401)
    return await call_next(request)


def _client_ip(request: Request) -> str:
    """리버스 프록시 뒤에서는 프록시 IP가 아니라 원 접속자 IP로 시도를 센다.

    프록시를 거치지 않으면 이 헤더는 없으므로 접속 소켓 주소를 그대로 쓴다.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _is_https(request: Request) -> bool:
    """TLS는 보통 프록시에서 끝나므로 헤더를 함께 본다."""
    return (request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"
            or request.url.scheme == "https")


@app.get("/api/auth/status")
def auth_status(request: Request):
    return {"authenticated": auth.token_valid(request.cookies.get(auth.COOKIE_NAME))}


@app.post("/api/auth/login")
async def auth_login(request: Request):
    ip = _client_ip(request)
    if auth.rate_limited(ip):
        return JSONResponse(
            {"ok": False, "error": "시도 횟수를 초과했습니다. 5분 뒤에 다시 시도해 주세요."},
            status_code=429)

    payload = await request.json()
    auth.record_attempt(ip)
    if not auth.pin_matches(payload.get("pin", "")):
        return JSONResponse({"ok": False, "error": "번호가 올바르지 않습니다."}, status_code=401)

    auth.clear_attempts(ip)
    resp = JSONResponse({"ok": True})
    resp.set_cookie(
        auth.COOKIE_NAME, auth.issue_token(),
        max_age=auth.SESSION_DAYS * 86400,
        httponly=True, samesite="lax",
        # HTTPS 뒤에 있을 때만 Secure를 붙인다 — 로컬 HTTP 접속에서 쿠키가 막히지 않도록.
        secure=_is_https(request),
    )
    return resp


@app.post("/api/auth/logout")
def auth_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth.COOKIE_NAME)
    return resp


@app.get("/api/models")
def list_models():
    conn = get_conn()
    rows = conn.execute("SELECT DISTINCT model FROM calls ORDER BY model").fetchall()
    conn.close()
    return [r["model"] for r in rows]


@app.get("/api/prompt-versions")
def list_prompt_versions(model: str):
    conn = get_conn()
    rows = conn.execute(
        "SELECT DISTINCT prompt_version FROM calls WHERE model=? AND 조건='rag' AND prompt_version != ? ORDER BY prompt_version",
        (model, GENERIC_PROMPT_VERSION),
    ).fetchall()
    conn.close()
    return [r["prompt_version"] for r in rows]


@app.get("/api/summary")
def summary(model: str, chatbot_version: str):
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT status, prompt_tokens, candidates_tokens, thinking_tokens FROM calls
        WHERE model=? AND (
            (조건='rag' AND prompt_version=?) OR (조건='standalone' AND prompt_version=?)
        )
        """,
        (model, chatbot_version, GENERIC_PROMPT_VERSION),
    ).fetchall()
    conn.close()

    price_in, price_out = price_for(model)
    total = len(rows)
    success = sum(1 for r in rows if r["status"] == "success")
    failed = sum(1 for r in rows if r["status"] == "failed")
    pending = sum(1 for r in rows if r["status"] == "pending")
    cost = sum(
        ((r["prompt_tokens"] or 0) * price_in + ((r["candidates_tokens"] or 0) + (r["thinking_tokens"] or 0)) * price_out) / 1_000_000
        for r in rows
    )
    return {
        "total": total, "success": success, "failed": failed, "pending": pending, "cost": round(cost, 4),
    }


@app.get("/api/grades")
def grades(model: str):
    conn = get_conn()
    rows = conn.execute(
        "SELECT DISTINCT 한국어_등급 AS grade FROM calls WHERE model=? AND 한국어_등급 IS NOT NULL ORDER BY 한국어_등급",
        (model,),
    ).fetchall()
    conn.close()
    return [r["grade"] for r in rows]


@app.get("/api/changelog")
def changelog():
    return PROMPT_CHANGELOG


@app.get("/api/detection-metrics")
def detection_metrics_endpoint(model: str, chatbot_version: str,
                               condition: str = Query(default="rag")):
    """오류 위치 탐지 Recall/Precision/F1.

    조건 A(rag)와 조건 B(standalone, 동일 프롬프트)는 출력 형식이 같으므로 동일하게 적용된다.
    범용 조건(자유 서술형)에는 적용하지 않는다 — '1)고칠 곳' 정형 포맷이 있는 응답에만 유효.
    """
    conn = get_conn()
    rows = conn.execute(
        "SELECT 표본_번호, 문장, raw_response FROM calls "
        "WHERE model=? AND 조건=? AND prompt_version=? AND status='success'",
        (model, condition, chatbot_version),
    ).fetchall()
    conn.close()
    return detection_metrics.compute_detection_metrics([dict(r) for r in rows])


# 비교 대상 조건. 챗봇(rag)을 어느 조건과 나란히 볼지 고른다.
COMPARE_TARGETS = {
    # 범용 조건: 시스템 프롬프트도 RAG도 없는 세 번째 축(논문에는 서술되지 않은 탐색용)
    "generic": {
        "condition": "standalone",
        "prompt_version": GENERIC_PROMPT_VERSION,
        "label": "범용 조건 (시스템 프롬프트 없음, RAG 없음)",
    },
    # 조건 B: 동일 프롬프트에서 유사 사례 검색만 제거 — 논문 333번째 문단의 대조 조건
    "standalone": {
        "condition": "standalone",
        "prompt_version": None,  # 챗봇과 같은 프롬프트 버전을 쓴다
        "label": "챗봇 동일 프롬프트, RAG 미적용 (조건 B)",
    },
}


@app.get("/api/compare-targets")
def compare_targets():
    return [{"key": k, "label": v["label"]} for k, v in COMPARE_TARGETS.items()]


# 말뭉치 참조 교정과 원문 문맥 캐시 (build_reference_cache.py가 생성)
REFERENCE_CACHE_PATH = Path(__file__).resolve().parent / "reference_cache.json"
_reference_cache: "dict | None" = None


def get_reference_cache() -> dict:
    """참조 교정 캐시를 로드한다. 파일이 없으면 빈 딕셔너리를 반환한다."""
    global _reference_cache
    if _reference_cache is None:
        if REFERENCE_CACHE_PATH.exists():
            _reference_cache = json.loads(REFERENCE_CACHE_PATH.read_text(encoding="utf-8"))
        else:
            _reference_cache = {}
    return _reference_cache


@app.get("/api/pairs")
def pairs(
    model: str,
    chatbot_version: str,
    only_pairs: bool = True,
    compare: str = Query(default="generic", description="비교 대상: generic | standalone"),
    grade: "str | None" = Query(default=None),
    q: "str | None" = Query(default=None, description="문장 또는 응답 텍스트 검색어"),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    target = COMPARE_TARGETS.get(compare) or COMPARE_TARGETS["generic"]
    compare_version = target["prompt_version"] or chatbot_version

    conn = get_conn()
    chatbot_rows = conn.execute(
        "SELECT * FROM calls WHERE model=? AND 조건='rag' AND prompt_version=? AND status='success'",
        (model, chatbot_version),
    ).fetchall()
    generic_rows = conn.execute(
        "SELECT * FROM calls WHERE model=? AND 조건=? AND prompt_version=? AND status='success'",
        (model, target["condition"], compare_version),
    ).fetchall()
    conn.close()

    chatbot_by_key = {(r["표본_번호"], r["문장"]): r for r in chatbot_rows}
    generic_by_key = {(r["표본_번호"], r["문장"]): r for r in generic_rows}
    reference_cache = get_reference_cache()

    keys = set(chatbot_by_key) | set(generic_by_key)
    result = []
    for key in keys:
        chat = chatbot_by_key.get(key)
        gen = generic_by_key.get(key)
        if only_pairs and (chat is None or gen is None):
            continue
        ref = chat or gen
        if grade and ref["한국어_등급"] != grade:
            continue
        if q:
            haystack = " ".join(filter(None, [
                key[1],
                chat["raw_response"] if chat else "",
                gen["raw_response"] if gen else "",
            ]))
            if q.lower() not in haystack.lower():
                continue
        cached = reference_cache.get(f"{key[0]}|{key[1]}", {})
        result.append({
            "sample_id": key[0],
            "sentence": key[1],
            "grade": ref["한국어_등급"],
            "error_word_count": ref["오류어절수"],
            "chatbot": {
                "response": chat["raw_response"],
                "rag_examples": chat["rag_examples"],
            } if chat else None,
            "generic": {
                "response": gen["raw_response"],
            } if gen else None,
            # 말뭉치 참조 교정. 챗봇과 달리 학습자의 글 전체를 보고 이루어진 판단이므로,
            # 두 조건의 교정이 갈릴 때 판단 근거가 된다.
            "reference": cached.get("edits", []),
            "context": cached.get("context", []),
        })
    result.sort(key=lambda x: x["sample_id"])
    total = len(result)
    page = result[offset:offset + limit]
    return {"total": total, "limit": limit, "offset": offset, "items": page,
            "compare_label": target["label"]}


# ---------------------------------------------------------------------------
# 판정 API — 논문 3.6.2 표 3-7 기준 연구자 최종 확정 절차
# ---------------------------------------------------------------------------

@app.get("/api/judgment/sentence")
def judgment_sentence(
    model: str,
    prompt_version: str = "v1.4",
    condition: str = Query(default="rag"),
    auto_candidate: "str | None" = Query(default=None),
    recheck: bool = Query(default=False),
    sample_id: "int | None" = Query(default=None),
    sentence: "str | None" = Query(default=None),
):
    """아직 판정하지 않은 사례가 있는 다음 '문장' 하나와, 그 문장의 모든 사례를 준다.

    한 문장에 오류가 둘이면 사례도 둘인데, 한 건씩 따로 보면 문장 안에서 두 오류가
    어떻게 얽혀 있는지 알 수 없다. 예를 들어 챗봇이 두 오류를 한 항목으로 묶어 지적한
    경우는 함께 보아야 판정할 수 있다. 그래서 문장 단위로 묶어 넘긴다.

    말뭉치 참조 교정은 학습자가 쓴 글 전체를 보고 이루어진 판단이므로 원문 문맥도 함께 준다.

    sample_id와 sentence를 주면 큐 순서를 무시하고 그 문장을 그대로 연다 — 이미 판정을
    마친 문장으로 되돌아가 다시 보거나 고치는 용도다.
    """
    conn = get_conn()
    # ds_layer=1(순수 문체 층위 교정)은 판정 대상에서 분리해 별도 집계한다(부록 C.3(1)).
    where = ["model=?", "prompt_version=?", "조건=?", "ds_layer=0"]
    args: list = [model, prompt_version, condition]
    if recheck:
        where += ["in_recheck_sample=1", "recheck_category IS NULL"]
    else:
        where.append("final_category IS NULL")
    if auto_candidate:
        where.append("auto_candidate=?")
        args.append(auto_candidate)
    clause = " AND ".join(where)

    remaining = conn.execute(
        f"SELECT COUNT(*) c FROM cases_view WHERE {clause}", args).fetchone()["c"]
    if sample_id is not None and sentence is not None:
        head = conn.execute(
            "SELECT 표본_번호, 문장 FROM cases_view WHERE model=? AND prompt_version=? "
            "AND 조건=? AND 표본_번호=? AND 문장=? LIMIT 1",
            (model, prompt_version, condition, sample_id, sentence)).fetchone()
    else:
        head = conn.execute(
            f"SELECT 표본_번호, 문장 FROM cases_view WHERE {clause} "
            f"ORDER BY 표본_번호, case_index LIMIT 1", args).fetchone()
    if head is None:
        conn.close()
        return {"remaining": remaining, "sentence": None, "items": [],
                "reference": [], "context": []}

    rows = conn.execute(
        "SELECT * FROM cases_view WHERE model=? AND prompt_version=? AND 조건=? "
        "AND 표본_번호=? AND 문장=? ORDER BY case_index",
        (model, prompt_version, condition, head["표본_번호"], head["문장"])).fetchall()
    conn.close()

    items = []
    for r in rows:
        d = dict(r)
        # 판정 편향 방지: 조건과 모델 라벨, 재판정 시 1차 판정 결과를 숨긴다
        for k in ("model", "조건", "prompt_version"):
            d.pop(k, None)
        if recheck:
            for k in ("final_category", "final_subtype", "note", "judged_at"):
                d.pop(k, None)
        items.append(d)

    cached = get_reference_cache().get(f"{head['표본_번호']}|{head['문장']}", {})
    return {
        "remaining": remaining,
        "sample_id": head["표본_번호"],
        "sentence": head["문장"],
        "items": items,
        "reference": cached.get("edits", []),
        "context": cached.get("context", []),
    }


@app.get("/api/judgment/recent")
def judgment_recent(model: str, prompt_version: str = "v1.4", condition: str = "rag",
                    limit: int = 10, recheck: bool = False):
    """최근에 판정한 문장 목록 — 되돌아가서 다시 보거나 고치는 용도.

    recheck=true이면 재판정 기록(recheck_at) 기준으로 최근 목록을 준다.
    """
    conn = get_conn()
    if recheck:
        rows = conn.execute(
            "SELECT 표본_번호, 문장, COUNT(*) n, MAX(recheck_at) t FROM judgments "
            "WHERE model=? AND prompt_version=? AND 조건=? AND in_recheck_sample=1 "
            "AND recheck_category IS NOT NULL "
            "GROUP BY 표본_번호, 문장 ORDER BY t DESC LIMIT ?",
            (model, prompt_version, condition, limit)).fetchall()
    else:
        rows = conn.execute(
            "SELECT 표본_번호, 문장, COUNT(*) n, MAX(judged_at) t FROM judgments "
            "WHERE model=? AND prompt_version=? AND 조건=? AND final_category IS NOT NULL "
            "GROUP BY 표본_번호, 문장 ORDER BY t DESC LIMIT ?",
            (model, prompt_version, condition, limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/judgment/prompt-versions")
def judgment_prompt_versions(model: str):
    """판정 사례가 실제로 생성된 프롬프트 판본 목록.

    calls에 응답이 있어도 edit_cases를 만들지 않았으면 판정할 것이 없으므로,
    calls가 아니라 edit_cases를 기준으로 한다.
    """
    conn = get_conn()
    rows = conn.execute(
        "SELECT DISTINCT prompt_version FROM cases_view WHERE model=? ORDER BY prompt_version",
        (model,)).fetchall()
    conn.close()
    return [r["prompt_version"] for r in rows]


@app.get("/api/judgment/categories")
def judgment_categories():
    """표 3-7의 범주와 세부 유형, 부록 C.1의 판정 절차, 그리고 예/아니오 결정 트리."""
    return {
        "categories": judgment_db.CATEGORIES,
        "extra_categories": judgment_db.EXTRA_CATEGORIES,
        "procedure": judgment_db.PROCEDURE,
        "procedure_over": judgment_db.PROCEDURE_OVER,
        "tree": judgment_db.DECISION_TREE,
    }


@app.get("/api/judgment/progress")
def judgment_progress(model: str, prompt_version: str = "v1.4", condition: str = "rag"):
    conn = get_conn()
    # 판정 대상은 ds_layer=0. 문체 층위(DS) 사례는 별도 집계(ds_total/ds_untouched)로만 보고.
    base = "FROM cases_view WHERE model=? AND prompt_version=? AND 조건=? AND ds_layer=0"
    args = (model, prompt_version, condition)
    ds_row = conn.execute(
        "SELECT COUNT(*) c, SUM(CASE WHEN 챗봇_고칠곳 IS NULL THEN 1 ELSE 0 END) u "
        "FROM cases_view WHERE model=? AND prompt_version=? AND 조건=? AND ds_layer=1",
        args).fetchone()
    total = conn.execute(f"SELECT COUNT(*) c {base}", args).fetchone()["c"]
    judged = conn.execute(
        f"SELECT COUNT(*) c {base} AND final_category IS NOT NULL", args).fetchone()["c"]
    by_auto = conn.execute(
        f"SELECT auto_candidate, COUNT(*) c, "
        f"SUM(CASE WHEN final_category IS NOT NULL THEN 1 ELSE 0 END) judged, "
        f"SUM(in_recheck_sample) recheck_c, "
        f"SUM(CASE WHEN in_recheck_sample=1 AND recheck_category IS NOT NULL THEN 1 ELSE 0 END) recheck_judged "
        f"{base} GROUP BY auto_candidate", args).fetchall()
    by_final = conn.execute(
        f"SELECT final_category, final_subtype, COUNT(*) c {base} "
        f"AND final_category IS NOT NULL GROUP BY final_category, final_subtype", args).fetchall()
    # 범주를 바꾸지 않는 부가 표시(과잉 수정의 성격, 문맥 의존 미탐지 등)를 따로 센다.
    by_flag = conn.execute(
        f"SELECT flag, COUNT(*) c {base} AND flag IS NOT NULL GROUP BY flag", args).fetchall()
    recheck_total = conn.execute(
        f"SELECT COUNT(*) c {base} AND in_recheck_sample=1", args).fetchone()["c"]
    recheck_done = conn.execute(
        f"SELECT COUNT(*) c {base} AND in_recheck_sample=1 AND recheck_category IS NOT NULL",
        args).fetchone()["c"]
    conn.close()
    return {
        "total": total, "judged": judged,
        "by_auto": [dict(r) for r in by_auto],
        "by_final": [dict(r) for r in by_final],
        "by_flag": [dict(r) for r in by_flag],
        "recheck_total": recheck_total, "recheck_done": recheck_done,
        "ds_total": ds_row["c"], "ds_untouched": ds_row["u"] or 0,
    }


@app.get("/api/judgment/cases")
def judgment_cases(
    model: str,
    prompt_version: str = "v1.4",
    condition: str = "rag",
    auto_candidate: "str | None" = Query(default=None),
    status: str = Query(default="unjudged", description="unjudged | judged | all"),
    recheck: bool = Query(default=False, description="재판정 모드: 이전 판정을 숨긴 채 재판정 표본만"),
    limit: int = Query(default=1, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
):
    """판정 대상 사례를 반환한다.

    recheck=true이면 재판정 표본만 대상으로 하며, 1차 판정 결과(final_*)를 응답에서 제외해
    연구자가 이전 판정을 보지 못하게 한다(논문 334번째 문단의 판정자 내 신뢰도 절차).
    """
    conn = get_conn()
    where = ["model=?", "prompt_version=?", "조건=?"]
    args: list = [model, prompt_version, condition]

    if recheck:
        where.append("in_recheck_sample=1")
        if status == "unjudged":
            where.append("recheck_category IS NULL")
        elif status == "judged":
            where.append("recheck_category IS NOT NULL")
    else:
        if status == "unjudged":
            where.append("final_category IS NULL")
        elif status == "judged":
            where.append("final_category IS NOT NULL")

    if auto_candidate:
        where.append("auto_candidate=?")
        args.append(auto_candidate)

    clause = " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) c FROM cases_view WHERE {clause}", args).fetchone()["c"]
    rows = conn.execute(
        f"SELECT * FROM cases_view WHERE {clause} ORDER BY 표본_번호, case_index "
        f"LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
    conn.close()

    items = []
    for r in rows:
        d = dict(r)
        # 판정 편향 방지: 조건/모델 라벨과(재판정 시) 1차 판정 결과를 숨긴다
        d.pop("model", None)
        d.pop("조건", None)
        d.pop("prompt_version", None)
        if recheck:
            for k in ("final_category", "final_subtype", "note", "judged_at"):
                d.pop(k, None)
        items.append(d)
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@app.post("/api/judgment/judge")
def judgment_judge(payload: dict):
    """사례 하나의 최종 범주를 확정한다.

    payload: {case_id, category, subtype, note, recheck}
    """
    case_id = payload.get("case_id")
    category = payload.get("category")
    subtype = payload.get("subtype") or None
    flag = payload.get("flag") or None
    path = payload.get("decision_path") or None
    note = payload.get("note") or None
    recheck = bool(payload.get("recheck"))

    known = {**judgment_db.CATEGORIES, **judgment_db.EXTRA_CATEGORIES}
    if category not in known:
        return {"ok": False, "error": f"알 수 없는 범주: {category}"}
    valid_subtypes = known[category]
    if valid_subtypes and subtype not in valid_subtypes:
        return {"ok": False, "error": f"'{category}'의 세부 유형이 아님: {subtype}"}
    if not valid_subtypes:
        subtype = None

    now = datetime.now(timezone.utc).isoformat()
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")

    # 판정은 edit_cases가 아니라 judgments에 남긴다 — 파서를 고쳐 사례를 다시 만들어도
    # 판정이 사라지지 않도록 재생성에도 변하지 않는 case_key에 붙인다.
    case = conn.execute(
        "SELECT model, prompt_version, 조건, 표본_번호, 문장, case_key FROM cases_view WHERE id=?",
        (case_id,)).fetchone()
    if case is None:
        conn.close()
        return {"ok": False, "error": f"사례를 찾을 수 없습니다: {case_id}"}

    ident = (case["model"], case["prompt_version"], case["조건"],
             case["표본_번호"], case["문장"], case["case_key"])
    with conn:
        conn.execute(
            "INSERT INTO judgments (model, prompt_version, 조건, 표본_번호, 문장, case_key) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING", ident)
        if recheck:
            conn.execute(
                "UPDATE judgments SET recheck_category=?, recheck_subtype=?, recheck_path=?, "
                "recheck_note=?, recheck_at=? "
                "WHERE model=? AND prompt_version=? AND 조건=? AND 표본_번호=? AND 문장=? AND case_key=?",
                (category, subtype, path, note, now, *ident))
        else:
            conn.execute(
                "UPDATE judgments SET final_category=?, final_subtype=?, flag=?, decision_path=?, "
                "note=?, judged_at=? "
                "WHERE model=? AND prompt_version=? AND 조건=? AND 표본_번호=? AND 문장=? AND case_key=?",
                (category, subtype, flag, path, note, now, *ident))
    conn.close()
    return {"ok": True}


@app.post("/api/judgment/undo")
def judgment_undo(payload: dict):
    """직전에 확정한 판정을 취소한다.

    판정은 마지막 답을 고르는 순간 바로 저장된다(확인 단계를 두면 사례마다 누름이
    한 번씩 늘어난다). 대신 잘못 눌렀을 때 되돌릴 수 있어야 한다.
    """
    case_id = payload.get("case_id")
    recheck = bool(payload.get("recheck"))

    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    case = conn.execute(
        "SELECT model, prompt_version, 조건, 표본_번호, 문장, case_key FROM cases_view WHERE id=?",
        (case_id,)).fetchone()
    if case is None:
        conn.close()
        return {"ok": False, "error": f"사례를 찾을 수 없습니다: {case_id}"}

    ident = (case["model"], case["prompt_version"], case["조건"],
             case["표본_번호"], case["문장"], case["case_key"])
    where = ("WHERE model=? AND prompt_version=? AND 조건=? AND 표본_번호=? "
             "AND 문장=? AND case_key=?")
    with conn:
        if recheck:
            conn.execute(
                f"UPDATE judgments SET recheck_category=NULL, recheck_subtype=NULL, "
                f"recheck_path=NULL, recheck_at=NULL {where}", ident)
        else:
            conn.execute(
                f"UPDATE judgments SET final_category=NULL, final_subtype=NULL, flag=NULL, "
                f"decision_path=NULL, note=NULL, judged_at=NULL {where}", ident)
        # 아무 판정도 남지 않았고 재판정 표본도 아니면 행 자체를 지운다.
        conn.execute(
            f"DELETE FROM judgments {where} AND final_category IS NULL "
            f"AND recheck_category IS NULL AND in_recheck_sample=0", ident)
    conn.close()
    return {"ok": True}


@app.post("/api/judgment/recheck-sample")
def judgment_recheck_sample(payload: dict):
    """1차 판정 완료분에서 재판정 표본을 무작위 추출한다(논문 334번째 문단: 20~30%).

    payload: {model, prompt_version, condition, ratio, seed}
    """
    import random

    model = payload["model"]
    prompt_version = payload.get("prompt_version", "v1.4")
    condition = payload.get("condition", "rag")
    ratio = float(payload.get("ratio", 0.25))
    seed = int(payload.get("seed", 42))

    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT case_key, 표본_번호, 문장, final_category FROM cases_view "
        "WHERE model=? AND prompt_version=? AND 조건=? AND final_category IS NOT NULL",
        (model, prompt_version, condition)).fetchall()

    # 1차 판정 범주별 층화 추출
    by_cat: dict[str, list[tuple]] = {}
    for r in rows:
        by_cat.setdefault(r["final_category"], []).append(
            (r["표본_번호"], r["문장"], r["case_key"]))

    rng = random.Random(seed)
    picked: list[tuple] = []
    for cat, keys in by_cat.items():
        k = max(1, round(len(keys) * ratio))
        picked.extend(rng.sample(keys, min(k, len(keys))))

    with conn:
        conn.execute(
            "UPDATE judgments SET in_recheck_sample=0 "
            "WHERE model=? AND prompt_version=? AND 조건=?",
            (model, prompt_version, condition))
        for 표본, 문장, key in picked:
            conn.execute(
                "UPDATE judgments SET in_recheck_sample=1 WHERE model=? AND prompt_version=? "
                "AND 조건=? AND 표본_번호=? AND 문장=? AND case_key=?",
                (model, prompt_version, condition, 표본, 문장, key))
    conn.close()
    return {"ok": True, "판정완료": len(rows), "재판정표본": len(picked),
            "비율": round(len(picked) / len(rows), 4) if rows else 0, "seed": seed}


@app.get("/api/judgment/reliability")
def judgment_reliability(model: str, prompt_version: str = "v1.4", condition: str = "rag"):
    """판정자 내 신뢰도: 단순 일치율과 Cohen's kappa(논문 334번째 문단)."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT final_category, recheck_category FROM cases_view "
        "WHERE model=? AND prompt_version=? AND 조건=? AND in_recheck_sample=1 "
        "AND final_category IS NOT NULL AND recheck_category IS NOT NULL",
        (model, prompt_version, condition)).fetchall()
    conn.close()

    n = len(rows)
    if n == 0:
        return {"n": 0, "agreement": None, "kappa": None, "confusion": []}

    cats = list(judgment_db.CATEGORIES.keys()) + list(judgment_db.EXTRA_CATEGORIES.keys())
    matrix = {a: {b: 0 for b in cats} for a in cats}
    agree = 0
    for r in rows:
        a, b = r["final_category"], r["recheck_category"]
        if a in matrix and b in matrix[a]:
            matrix[a][b] += 1
        if a == b:
            agree += 1

    po = agree / n
    pe = sum(
        (sum(matrix[c].values()) / n) * (sum(matrix[a][c] for a in cats) / n)
        for c in cats
    )
    kappa = (po - pe) / (1 - pe) if pe < 1 else None
    return {
        "n": n,
        "agreement": round(po, 4),
        "kappa": round(kappa, 4) if kappa is not None else None,
        "confusion": [{"1차": a, **{b: matrix[a][b] for b in cats}} for a in cats],
    }


@app.get("/api/judgment/export")
def judgment_export(model: str, prompt_version: str = "v1.4", condition: str = "rag"):
    """판정 결과 전체를 CSV로 내려받는다(논문 결과표 작성용)."""
    import csv
    import io

    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM cases_view WHERE model=? AND prompt_version=? AND 조건=? "
        "ORDER BY 표본_번호, case_index", (model, prompt_version, condition)).fetchall()
    conn.close()
    if not rows:
        return Response(content="", media_type="text/csv")

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0].keys())
    writer.writeheader()
    for r in rows:
        writer.writerow(dict(r))
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="judgment_{model}_{prompt_version}_{condition}.csv"'},
    )


if FRONTEND_DIST.exists():
    # 정적 파일은 아래 캐치올이 전부 서빙한다 (/app/ 포함).
    @app.get("/{full_path:path}")
    def spa(full_path: str):
        # /eval/ 서브패스 서비스: 프록시가 접두사를 그대로 넘겨도, LAN에서 직접
        # /eval/... 로 접속해도 동작하도록 접두사를 벗기고 dist에서 찾는다.
        if full_path == "eval" or full_path.startswith("eval/"):
            full_path = full_path[4:].lstrip("/")
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
