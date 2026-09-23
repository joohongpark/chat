"""학습자 실험 플랫폼 백엔드.

동의 → 배경 정보 + 사전 설문 → 쓰기 활동 3회(초고 → 피드백 → 자유 질문 → 수정고)
→ 사후 설문의 참여자 여정과 관리자 대시보드 API를 제공한다.

피드백 파이프라인(RAG 검색 → 프롬프트 템플릿 → Gemini 호출)은
chatbot/app.py의 로직을 그대로 이식했으며, rag.py와 프롬프트.json은
원본의 바이트 동일 복사본이다. 모델명만 설정(model_name)으로 뺐다.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import re
import secrets
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types
from pydantic import BaseModel

import db
from rag import get_rag_examples

KST = ZoneInfo("Asia/Seoul")
SESSION_COUNT = 3
MAX_TURNS_CONTEXT = 20  # 최근 20턴(10 user + 10 model)만 Gemini에 전송 (chatbot과 동일)

# --- DB (STUDY_DB / STUDY_BACKUP_DIR 환경변수로 경로 재지정 가능 — 테스트용) ---
db.init_db(Path(os.environ.get("STUDY_DB", BASE / "study.db")),
           Path(os.environ.get("STUDY_BACKUP_DIR", BASE / "backups")))

# --- 관리자 비밀번호: 환경변수 ADMIN_PASSWORD 우선, 없으면 admin_secret 파일(권한 600) ---
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
if not ADMIN_PASSWORD:
    secret_file = BASE / "admin_secret"
    if secret_file.exists():
        ADMIN_PASSWORD = secret_file.read_text(encoding="utf-8").strip()
if not ADMIN_PASSWORD:
    print("WARNING: 관리자 비밀번호가 없습니다 (ADMIN_PASSWORD 또는 backend/admin_secret). /admin 사용 불가.")

admin_tokens: set[str] = set()

# --- OpenRouter (기본 경로): 같은 gemma-4-31b-it를 유료 인프라에서 호출 ---
# Google 무료 티어의 만성 500/504 장애(2026-09-12~13 참여자 이탈 2건) 대응.
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY")
if not OPENROUTER_API_KEY:
    print("WARNING: OPENROUTER_API_KEY not set. Google API만 사용합니다.")

# --- Gemini (폴백 경로) ---
api_key = os.environ.get("GEMINI_API_KEY")
if not api_key:
    print("WARNING: GEMINI_API_KEY not set. 피드백 요청이 실패합니다.")
    client = None
else:
    # 기본 30초. 실제 호출은 설정 feedback_timeout_secs를 per-request로 적용한다.
    # (gemma API가 응답 없이 무한 대기하는 사례 대비 — 2026-09-13 장애)
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=30_000))

# --- 프롬프트 (chatbot과 동일 파일) ---
with open(BASE / "프롬프트.json", "r", encoding="utf-8") as f:
    prompt_config = json.load(f)
system_instruction = next(m["content"] for m in prompt_config["messages"] if m["role"] == "system")
user_template = next(m["content"] for m in prompt_config["messages"] if m["role"] == "user")
decoding = prompt_config["decoding"]

# --- 콘텐츠 ---
def _load_content(name: str) -> dict:
    with open(BASE / "content" / name, "r", encoding="utf-8") as fp:
        return json.load(fp)

CONSENT = _load_content("consent.json")
SURVEY = _load_content("survey.json")
TOPICS = _load_content("topics.json")["topics"]
EXPERT = _load_content("expert.json")

# 콘텐츠 JSON 핫리로드: 파일이 바뀌면 서버 재시작 없이 다음 요청에서 반영.
# (참조를 유지하기 위해 in-place로 갱신한다)
_content_mtimes: dict = {}

def _refresh_content() -> None:
    targets = [
        ("consent.json", CONSENT, None),
        ("survey.json", SURVEY, None),
        ("topics.json", TOPICS, "topics"),
        ("expert.json", EXPERT, None),
    ]
    for name, ref, key in targets:
        path = BASE / "content" / name
        try:
            mt = path.stat().st_mtime
        except OSError:
            continue
        if _content_mtimes.get(name) == mt:
            continue
        try:
            data = _load_content(name)
        except Exception as e:
            print(f"[CONTENT] {name} 재로드 실패(기존 내용 유지): {e}")
            continue
        if key:
            data = data[key]
        if isinstance(ref, dict):
            ref.clear(); ref.update(data)
        else:
            ref.clear(); ref.extend(data)
        _content_mtimes[name] = mt
        print(f"[CONTENT] {name} 재로드 완료")

_refresh_content()

app = FastAPI()

# 접속 로그에 KST 타임스탬프 (다음 재시작부터 적용)
import logging as _logging
from datetime import datetime as _dt, timezone as _tz, timedelta as _td
_KST = _tz(_td(hours=9))

class KSTLogFormatter(_logging.Formatter):
    def formatTime(self, record, datefmt=None):
        return _dt.fromtimestamp(record.created, _KST).strftime("%m-%d %H:%M:%S")

for _name in ("uvicorn.access", "uvicorn.error"):
    for _h in _logging.getLogger(_name).handlers:
        _h.setFormatter(KSTLogFormatter("%(asctime)s KST %(levelname)s: %(message)s"))


@app.middleware("http")
async def _content_hot_reload(request, call_next):
    _refresh_content()
    return await call_next(request)


# ---------------------------------------------------------------------------
# 공통
# ---------------------------------------------------------------------------

def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("82") and len(digits) >= 11:
        digits = "0" + digits[2:]
    return digits


def valid_phone(phone: str) -> bool:
    # 문자 기프티콘 발송이 가능한 한국 휴대폰 번호만 허용
    return len(phone) == 11 and phone.startswith("010")


def kst_iso(ts: Optional[float]) -> Optional[str]:
    if not ts:
        return None
    return datetime.fromtimestamp(ts, KST).strftime("%Y-%m-%d %H:%M:%S")


def require_participant(authorization: Optional[str]) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    pid = db.get_token_participant(authorization.removeprefix("Bearer "))
    if not pid:
        raise HTTPException(status_code=401, detail="세션이 만료되었습니다. 전화번호로 다시 시작해 주세요.")
    p = db.get_participant(pid)
    if not p:
        raise HTTPException(status_code=401, detail="참여자 정보를 찾을 수 없습니다.")
    return p


def require_admin(authorization: Optional[str]) -> None:
    if not ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="관리자 비밀번호가 설정되지 않았습니다.")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="관리자 인증이 필요합니다.")
    if authorization.removeprefix("Bearer ") not in admin_tokens:
        raise HTTPException(status_code=401, detail="유효하지 않은 관리자 토큰입니다.")


def settings_dict() -> dict:
    s = db.get_settings()
    return {
        "min_gap_days": int(s.get("min_gap_days", "3")),
        "post_deadline_hours": int(s.get("post_deadline_hours", "24")),
        "recruitment_open": s.get("recruitment_open", "1") == "1",
        "draft_min_chars": int(s.get("draft_min_chars", "30")),
        "draft_max_chars": int(s.get("draft_max_chars", "800")),
        "model_name": s.get("model_name", "gemini-2.5-flash"),
        "expert_code": s.get("expert_code", ""),
        "feedback_timeout_secs": int(s.get("feedback_timeout_secs", "30")),
        "feedback_budget_secs": int(s.get("feedback_budget_secs", "180")),
    }


def next_session_open_at(last_completed_ts: float, gap_days: int) -> float:
    """이전 활동 완료일 + gap_days일의 KST 자정(그날 0시)에 열림."""
    if gap_days <= 0:
        return last_completed_ts
    d = datetime.fromtimestamp(last_completed_ts, KST).date() + timedelta(days=gap_days)
    return datetime(d.year, d.month, d.day, tzinfo=KST).timestamp()


def participant_state(p: dict) -> dict:
    """참여자의 현재 여정 상태를 계산해 프런트가 그대로 그릴 수 있는 형태로 반환."""
    s = settings_dict()
    sessions = db.list_sessions(p["id"])
    pre = db.get_survey(p["id"], "pre")
    post = db.get_survey(p["id"], "post")
    done_sessions = [x for x in sessions if x["stage"] == "done"]
    in_progress = next((x for x in sessions if x["stage"] != "done"), None)

    now = time.time()
    step = "home"
    next_open_ts: Optional[float] = None
    post_deadline_ts: Optional[float] = None

    if p["ineligible"]:
        step = "ineligible"
    elif p["background_at"] is None:
        step = "background"
    elif pre is None:
        step = "pre_survey"
    elif post is not None:
        step = "done"
    elif len(done_sessions) >= SESSION_COUNT:
        step = "post_survey"
        last = max(x["completed_at"] for x in done_sessions)
        post_deadline_ts = last + s["post_deadline_hours"] * 3600
    elif in_progress is not None:
        step = "session"
    else:
        # 다음 활동 오픈 여부
        if done_sessions:
            last = max(x["completed_at"] for x in done_sessions)
            next_open_ts = next_session_open_at(last, s["min_gap_days"])
            step = "session_ready" if now >= next_open_ts else "session_locked"
            if step == "session_locked" and p.get("unlock_next"):
                step = "session_ready"
                next_open_ts = None
        else:
            step = "session_ready"

    next_no = len(done_sessions) + 1
    return {
        "step": step,
        "phone_tail": p["phone"][-4:],
        "lang": p["lang"],
        "sessions_done": len(done_sessions),
        "session_count": SESSION_COUNT,
        "next_session_no": next_no if next_no <= SESSION_COUNT else None,
        "next_topic": TOPICS[next_no - 1]["title"] if next_no <= SESSION_COUNT else None,
        "in_progress_session_id": in_progress["id"] if in_progress else None,
        "next_open_at": kst_iso(next_open_ts),
        "post_deadline": kst_iso(post_deadline_ts),
        "post_deadline_passed": bool(post_deadline_ts and now > post_deadline_ts),
        "pre_done": pre is not None,
        "post_done": post is not None,
        "session_dates": [kst_iso(x["completed_at"]) for x in done_sessions],
        "draft_min_chars": s["draft_min_chars"],
        "draft_max_chars": s["draft_max_chars"],
        "feedback_budget_secs": s["feedback_budget_secs"],
    }


# ---------------------------------------------------------------------------
# 피드백 파이프라인 (chatbot/app.py의 chat 핸들러 로직 그대로)
# ---------------------------------------------------------------------------

def split_sentences(text: str) -> list[str]:
    """초고를 문장 단위로 느슨하게 분리(마침표/물음표/느낌표/줄바꿈 기준).
    분리가 안 된 덩어리는 그대로 한 번에 챗봇에 전달된다(부드러운 실패)."""
    parts = re.split(r"(?<=[.!?。！？])\s+|\n+", text.strip())
    chunks = [p.strip() for p in parts if p and p.strip()]
    if not chunks:
        return [text.strip()]
    if len(chunks) > 10:  # API 호출 상한: 나머지는 마지막 덩어리로 합침
        chunks = chunks[:9] + [" ".join(chunks[9:])]
    return chunks


def _call_openrouter(msgs: list[dict], use_system: bool, model_name: str, timeout: float) -> tuple[str, str]:
    """OpenRouter로 동일 모델(google/<model_name>) 호출. (text, 공급자 라벨) 반환.

    bf16 공급자를 우선 시도하되(3장 분석과의 출력 정합), 해당 공급자가 죽어 있으면
    OpenRouter가 나머지 풀에서 살아있는 공급자로 자동 우회하게 한다(allow_fallbacks).
    2026-09-22 Venice 장애로 확인: 강제 필터(quantizations)는 풀을 좁혀 우회를 막고,
    양자화 라벨 자체도 유동적이라 응답별 실제 공급자를 기록하는 쪽이 연구 방어에 낫다."""
    body = {
        "model": f"google/{model_name}",
        "messages": ([{"role": "system", "content": system_instruction}] if use_system else [])
        + [{"role": "assistant" if m["role"] == "model" else "user", "content": m["text"]} for m in msgs],
        "temperature": decoding["temperature"],
        "top_p": decoding["top_p"],
        "max_tokens": decoding["max_tokens"],
        "provider": {"order": ["crusoe", "novita"], "allow_fallbacks": True},
    }
    r = httpx.post("https://openrouter.ai/api/v1/chat/completions",
                   headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}"},
                   json=body, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    if "error" in data:  # OpenRouter는 일부 오류를 200 본문으로 반환
        raise ValueError(str(data["error"])[:200])
    text = (data["choices"][0]["message"]["content"] or "").strip()
    if not text:
        raise ValueError("빈 응답")
    upstream = data.get("provider") or "unknown"
    print(f"[FEEDBACK] openrouter 경유 provider={upstream}")
    return text, f"openrouter:{upstream}"


def generate_feedback(session_id: str, learner_text: str, topic_ko: str) -> str:
    if not client and not OPENROUTER_API_KEY:
        raise HTTPException(status_code=500, detail="피드백 API 키가 설정되지 않았습니다.")

    rag_examples = get_rag_examples(learner_text)
    user_message = (
        user_template
        .replace("{{learner_text}}", learner_text)
        .replace("{{rag_examples}}", rag_examples)
        .replace("{{task_topic}}", topic_ko or "(없음)")
    )

    # 이전 대화 이력: 챗봇에 실제로 오간 턴(chunk/feedback)만, 최근 MAX_TURNS_CONTEXT 턴
    turns = [m for m in db.get_messages(session_id) if m["kind"] in ("chunk", "feedback")]
    history = turns[-MAX_TURNS_CONTEXT:]
    msgs = [{"role": t["role"], "text": t["text"]} for t in history]
    msgs.append({"role": "user", "text": user_message})

    s = settings_dict()
    model_name = s["model_name"]
    print(f"[FEEDBACK] session={session_id} model={model_name} history={len(history)} text={learner_text!r}")

    # Gemma 계열은 system instruction 미지원: 같은 시스템 프롬프트를
    # 대화의 첫 user 메시지 앞에 접어 넣어 전달한다 (내용 불변, 전달 방식만 다름)
    use_system = not model_name.lower().startswith("gemma")
    if not use_system and msgs:
        msgs[0] = {"role": msgs[0]["role"], "text": system_instruction + "\n\n" + msgs[0]["text"]}

    # 백엔드당 1회 시도, 전체 예산 = feedback_timeout_secs (프런트 fetch 35초보다 짧게 유지).
    # OpenRouter(기본) 실패 시 남은 예산 안에서 Google API로 폴백.
    # 재시도·대기 안내·포기 판단은 프런트가 담당한다.
    total = s["feedback_timeout_secs"]
    t0 = time.monotonic()
    feedback: Optional[str] = None
    provider: Optional[str] = None

    if OPENROUTER_API_KEY:
        try:
            feedback, provider = _call_openrouter(msgs, use_system, model_name,
                                                  timeout=max(5.0, total * 0.65))
        except Exception as e:
            print(f"[FEEDBACK ERROR] openrouter: {e}")

    if feedback is None and client:
        remaining = total - (time.monotonic() - t0)
        if remaining >= 3:
            try:
                contents = [types.Content(role=m["role"], parts=[types.Part(text=m["text"])])
                            for m in msgs]
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction if use_system else None,
                        temperature=decoding["temperature"],
                        top_p=decoding["top_p"],
                        max_output_tokens=decoding["max_tokens"],
                        # Google API는 최소 10초 데드라인을 요구 — remaining이 짧아도 10.5초 보장
                        # (최악 합계 ~24초로 프런트 fetch 35초 한도 안. 2026-09-23 400 오류 수정)
                        http_options=types.HttpOptions(timeout=max(10_500, int(remaining * 1000))),
                    ),
                )
                feedback = response.text
                if not feedback:
                    raise ValueError("빈 응답")
                provider = "google"
                print("[FEEDBACK] google 폴백 사용")
            except Exception as e:
                print(f"[FEEDBACK ERROR] google: {e}")

    if feedback is None:
        raise HTTPException(status_code=503,
                            detail={"message": "피드백 생성이 지연되고 있습니다.", "retryable": True})

    db.append_message(session_id, role="user", kind="chunk", text=user_message,
                      learner_text=learner_text, rag_examples=rag_examples)
    db.append_message(session_id, role="model", kind="feedback", text=feedback, provider=provider)
    return feedback


# ---------------------------------------------------------------------------
# 참여자 API
# ---------------------------------------------------------------------------

class EntryRequest(BaseModel):
    phone: str


class RegisterRequest(BaseModel):
    phone: str
    consent_answers: dict
    lang: str = "ko"


class BackgroundRequest(BaseModel):
    native_korean: str
    first_language: str = ""
    learn_period: str = ""
    topik: str = ""


class SurveyRequest(BaseModel):
    kind: str
    answers: dict


class TextRequest(BaseModel):
    text: str


class LangRequest(BaseModel):
    lang: str


@app.get("/api/health")
async def health():
    return {"ok": True}


@app.get("/api/content")
async def content():
    return {"consent": CONSENT, "survey": SURVEY, "topics": TOPICS, "recruitment_open": settings_dict()["recruitment_open"]}


@app.post("/api/entry")
async def entry(req: EntryRequest):
    phone = normalize_phone(req.phone)
    if not valid_phone(phone):
        raise HTTPException(status_code=422, detail="전화번호를 다시 확인해 주세요.")
    p = db.get_participant_by_phone(phone)
    if p:
        if p["phone_replaced"]:
            raise HTTPException(status_code=410, detail="연구 참여가 종료되었습니다.")
        token = secrets.token_urlsafe(32)
        db.create_token(token, p["id"])
        return {"status": "existing", "token": token, "state": participant_state(p)}
    if not settings_dict()["recruitment_open"]:
        return {"status": "closed"}
    return {"status": "new"}


@app.post("/api/register")
async def register(req: RegisterRequest):
    if not settings_dict()["recruitment_open"]:
        raise HTTPException(status_code=403, detail="지금은 새로운 참여를 받지 않습니다.")
    phone = normalize_phone(req.phone)
    if not valid_phone(phone):
        raise HTTPException(status_code=422, detail="전화번호를 다시 확인해 주세요.")
    if db.get_participant_by_phone(phone):
        raise HTTPException(status_code=409, detail="이미 등록된 전화번호입니다. 처음 화면에서 다시 시작해 주세요.")

    # 동의 검증: 확인 문항 5개 + 개인정보 동의 + 최종 동의 모두 참이어야 함
    a = req.consent_answers
    required = [item["id"] for item in CONSENT["confirm_items"]] + ["privacy", "agree"]
    if not all(a.get(k) is True for k in required):
        raise HTTPException(status_code=422, detail="모든 동의 항목을 확인해 주세요.")

    lang = req.lang if req.lang in ("ko", "en") else "ko"
    p = db.create_participant(phone, a, lang)
    token = secrets.token_urlsafe(32)
    db.create_token(token, p["id"])
    return {"status": "registered", "token": token, "state": participant_state(p)}


@app.get("/api/me")
async def me(authorization: Optional[str] = Header(default=None)):
    p = require_participant(authorization)
    return {"state": participant_state(p)}


@app.post("/api/lang")
async def set_lang(req: LangRequest, authorization: Optional[str] = Header(default=None)):
    p = require_participant(authorization)
    if req.lang in ("ko", "en"):
        db.set_lang(p["id"], req.lang)
    return {"ok": True}


@app.post("/api/background")
async def background(req: BackgroundRequest, authorization: Optional[str] = Header(default=None)):
    p = require_participant(authorization)
    if p["background_at"] is not None:
        raise HTTPException(status_code=409, detail="이미 응답했습니다.")
    native = req.native_korean == "yes"
    ineligible = native or req.topik in ("3+", "none_mid")
    db.set_background(p["id"], req.first_language.strip(), req.learn_period, req.topik, native, ineligible)
    return {"state": participant_state(db.get_participant(p["id"]))}


@app.post("/api/survey")
async def survey(req: SurveyRequest, authorization: Optional[str] = Header(default=None)):
    p = require_participant(authorization)
    if p["ineligible"]:
        raise HTTPException(status_code=403, detail="참여 대상이 아닙니다.")
    state = participant_state(p)
    if req.kind == "pre":
        if state["step"] != "pre_survey":
            raise HTTPException(status_code=409, detail="지금은 사전 설문 단계가 아닙니다.")
        required = [i["id"] for i in SURVEY["efficacy"]["items"]]
    elif req.kind == "post":
        if state["step"] != "post_survey":
            raise HTTPException(status_code=409, detail="지금은 사후 설문 단계가 아닙니다.")
        required = [i["id"] for i in SURVEY["efficacy"]["items"]] + \
                   [i["id"] for i in SURVEY["post_extra"]["items"] if i["type"] == "likert"]
    else:
        raise HTTPException(status_code=422, detail="알 수 없는 설문 종류입니다.")

    missing = [k for k in required if req.answers.get(k) is None]
    if missing:
        raise HTTPException(status_code=422, detail="응답하지 않은 문항이 있습니다.")
    db.save_survey(p["id"], req.kind, req.answers)
    return {"state": participant_state(db.get_participant(p["id"]))}


@app.post("/api/session/start")
async def session_start(authorization: Optional[str] = Header(default=None)):
    p = require_participant(authorization)
    state = participant_state(p)
    if state["step"] == "session" and state["in_progress_session_id"]:
        sid = state["in_progress_session_id"]
    elif state["step"] == "session_ready":
        no = state["next_session_no"]
        topic = TOPICS[no - 1]
        sess = db.create_session(p["id"], no, topic["id"])
        sid = sess["id"]
    elif state["step"] == "session_locked":
        raise HTTPException(status_code=409, detail=f"다음 쓰기 활동은 {state['next_open_at']}부터 할 수 있습니다.")
    else:
        raise HTTPException(status_code=409, detail="지금은 쓰기 활동 단계가 아닙니다.")
    return await session_detail(sid, authorization)


@app.get("/api/session/{sid}")
async def session_detail(sid: str, authorization: Optional[str] = Header(default=None)):
    p = require_participant(authorization)
    sess = db.get_session(sid, p["id"])
    if not sess:
        raise HTTPException(status_code=404, detail="활동을 찾을 수 없습니다.")
    topic = next(t for t in TOPICS if t["id"] == sess["topic_id"])
    msgs = [
        {"role": m["role"], "kind": m["kind"],
         "text": m["learner_text"] if m["role"] == "user" and m["learner_text"] else m["text"],
         "at": kst_iso(m["created_at"])}
        for m in db.get_messages(sid)
    ]
    s = settings_dict()
    chunks = json.loads(sess["chunks"]) if sess["chunks"] else []
    return {
        "id": sid, "session_no": sess["session_no"], "stage": sess["stage"],
        "topic": topic, "messages": msgs,
        "chunks_total": len(chunks), "next_chunk": sess["next_chunk"],
        "draft_min_chars": s["draft_min_chars"], "draft_max_chars": s["draft_max_chars"],
    }


@app.post("/api/session/{sid}/draft")
async def session_draft(sid: str, req: TextRequest, authorization: Optional[str] = Header(default=None)):
    """초고 제출: 문장 단위로 분리해 저장하고 stage를 feedback으로 전환.
    실제 피드백 생성은 /feedback-next를 문장 수만큼 호출하며 진행된다."""
    p = require_participant(authorization)
    sess = db.get_session(sid, p["id"])
    if not sess:
        raise HTTPException(status_code=404, detail="활동을 찾을 수 없습니다.")
    if sess["stage"] != "draft":
        raise HTTPException(status_code=409, detail="이미 초고를 제출했습니다.")
    text = req.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="글을 입력해 주세요.")
    chunks = split_sentences(text)
    db.append_message(sid, role="user", kind="draft", text=text, learner_text=text)
    db.set_session_chunks(sid, chunks)
    return {"chunks_total": len(chunks)}


@app.post("/api/session/{sid}/feedback-next")
def session_feedback_next(sid: str, authorization: Optional[str] = Header(default=None)):
    """다음 문장 하나에 대한 피드백을 생성. 마지막 문장이 끝나면 stage가 chat(검토)이 된다."""
    p = require_participant(authorization)
    sess = db.get_session(sid, p["id"])
    if not sess:
        raise HTTPException(status_code=404, detail="활동을 찾을 수 없습니다.")
    if sess["stage"] != "feedback":
        raise HTTPException(status_code=409, detail="지금은 피드백 단계가 아닙니다.")
    chunks = json.loads(sess["chunks"] or "[]")
    idx = sess["next_chunk"]
    if idx >= len(chunks):
        db.set_session_stage(sid, "chat")
        return {"done": True, "index": idx, "total": len(chunks)}
    topic = next(t for t in TOPICS if t["id"] == sess["topic_id"])
    feedback = generate_feedback(sid, chunks[idx], topic["title"]["ko"])
    db.advance_chunk(sid)
    done = idx + 1 >= len(chunks)
    if done:
        db.set_session_stage(sid, "chat")
    return {"done": done, "index": idx, "total": len(chunks),
            "sentence": chunks[idx], "feedback": feedback}


@app.post("/api/session/{sid}/revision")
async def session_revision(sid: str, req: TextRequest, authorization: Optional[str] = Header(default=None)):
    p = require_participant(authorization)
    sess = db.get_session(sid, p["id"])
    if not sess:
        raise HTTPException(status_code=404, detail="활동을 찾을 수 없습니다.")
    if sess["stage"] != "chat":
        raise HTTPException(status_code=409, detail="초고와 피드백 단계를 먼저 마쳐 주세요.")
    text = req.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="고쳐 쓴 글을 입력해 주세요.")
    # 수정고에는 재피드백 없음 (설계 확정): 저장 후 고정 격려 문구로 종료
    db.append_message(sid, role="user", kind="revision", text=text, learner_text=text)
    db.append_message(sid, role="model", kind="notice", text="revision_done")
    db.set_session_stage(sid, "done")
    p2 = db.get_participant(p["id"])
    return {"state": participant_state(p2)}


# ---------------------------------------------------------------------------
# 전문가 검토 (익명: 접속 코드 검증 후 응답과 제출 시각만 저장)
# ---------------------------------------------------------------------------

class ExpertVerifyRequest(BaseModel):
    code: str = ""


class ExpertSubmitRequest(BaseModel):
    code: str = ""
    answers: dict


def _check_expert_code(code: str) -> None:
    expected = settings_dict()["expert_code"]
    if expected and not secrets.compare_digest(code.strip(), expected):
        raise HTTPException(status_code=401, detail="접속 코드가 올바르지 않습니다.")


@app.get("/api/expert/content")
async def expert_content():
    return {"content": EXPERT, "need_code": bool(settings_dict()["expert_code"])}


@app.post("/api/expert/verify")
async def expert_verify(req: ExpertVerifyRequest):
    _check_expert_code(req.code)
    return {"ok": True}


@app.post("/api/expert/submit")
async def expert_submit(req: ExpertSubmitRequest):
    _check_expert_code(req.code)
    a = req.answers
    if a.get("consent") is not True:
        raise HTTPException(status_code=422, detail="설문 참여 동의가 필요합니다.")
    if a.get("writing_exp") == "없음":
        raise HTTPException(status_code=422, detail="쓰기 수업 경험이 있는 분만 참여하실 수 있습니다.")
    required = ["career", "writing_exp", "writing_period", "level", "active", "ai_exp"]
    for no in range(1, 7):
        required += [f"c{no}_{it['id']}" for it in EXPERT["ga_items"]]
        required += [f"c{no}_{it['id']}" for it in EXPERT["uc_items"]]
    required += [it["id"] for it in EXPERT["ea_items"]]
    required += [o["id"] for o in EXPERT["open_items"]]
    missing = [k for k in required if not a.get(k)]
    if missing:
        raise HTTPException(status_code=422, detail=f"응답하지 않은 문항이 {len(missing)}개 있습니다.")
    rid = db.save_expert_response(a)
    return {"ok": True, "id": rid}


# ---------------------------------------------------------------------------
# 관리자 API
# ---------------------------------------------------------------------------

class AdminAuthRequest(BaseModel):
    password: str


class SettingsRequest(BaseModel):
    settings: dict


class ReplaceRequest(BaseModel):
    confirm: str


@app.post("/api/admin/auth")
async def admin_auth(req: AdminAuthRequest):
    if not ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="관리자 비밀번호가 설정되지 않았습니다.")
    if not secrets.compare_digest(req.password, ADMIN_PASSWORD):
        raise HTTPException(status_code=401, detail="비밀번호가 틀렸습니다.")
    token = secrets.token_urlsafe(32)
    admin_tokens.add(token)
    return {"token": token}


@app.get("/api/admin/overview")
async def admin_overview(authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    out = []
    now = time.time()
    for p in db.list_participants():
        st = participant_state(p)
        sessions = db.list_sessions(p["id"])
        pre = db.get_survey(p["id"], "pre")
        post = db.get_survey(p["id"], "post")
        activity_ts = [p["consented_at"], p["background_at"]]
        activity_ts += [s["started_at"] for s in sessions] + [s["completed_at"] for s in sessions]
        activity_ts += [x["submitted_at"] for x in (pre, post) if x]
        last_activity = max(t for t in activity_ts if t)
        waiting = st["step"] in ("session_ready", "pre_survey", "post_survey", "background")
        delayed = waiting and (now - last_activity) > 2 * 86400
        post_late = None
        if post and sessions:
            done = [s["completed_at"] for s in sessions if s["completed_at"]]
            if len(done) >= SESSION_COUNT:
                limit = max(done) + settings_dict()["post_deadline_hours"] * 3600
                post_late = post["submitted_at"] > limit
        out.append({
            "id": p["id"], "phone": p["phone"], "phone_replaced": bool(p["phone_replaced"]),
            "consented_at": kst_iso(p["consented_at"]),
            "step": st["step"], "sessions_done": st["sessions_done"],
            "pre_done": st["pre_done"], "post_done": st["post_done"],
            "session_dates": st["session_dates"],
            "next_open_at": st["next_open_at"],
            "topik": p["topik"], "first_language": p["first_language"],
            "learn_period": p["learn_period"],
            "warn_topik": p["topik"] == "3+",
            "ineligible": bool(p["ineligible"]),
            "delayed": delayed,
            "post_late": post_late,
            "last_activity": kst_iso(last_activity),
            "reward_paid_at": kst_iso(p["reward_paid_at"]) if p["reward_paid_at"] else None,
            "completed": st["post_done"],
        })
    return {"participants": out, "settings": settings_dict()}


@app.get("/api/admin/participant/{pid}")
async def admin_participant(pid: str, authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    p = db.get_participant(pid)
    if not p:
        raise HTTPException(status_code=404, detail="참여자를 찾을 수 없습니다.")
    sessions = []
    for s in db.list_sessions(pid):
        topic = next(t for t in TOPICS if t["id"] == s["topic_id"])
        sessions.append({
            "session_no": s["session_no"], "stage": s["stage"],
            "topic": topic["title"]["ko"],
            "started_at": kst_iso(s["started_at"]), "completed_at": kst_iso(s["completed_at"]),
            "messages": [
                {"role": m["role"], "kind": m["kind"],
                 "text": m["learner_text"] if m["role"] == "user" and m["learner_text"] else m["text"],
                 "at": kst_iso(m["created_at"])}
                for m in db.get_messages(s["id"]) if m["kind"] != "notice"
            ],
        })
    surveys = {}
    for kind in ("pre", "post"):
        sv = db.get_survey(pid, kind)
        if sv:
            surveys[kind] = {"submitted_at": kst_iso(sv["submitted_at"]),
                             "answers": json.loads(sv["answers"])}
    return {
        "participant": {
            "id": p["id"], "phone": p["phone"], "consented_at": kst_iso(p["consented_at"]),
            "consent_answers": json.loads(p["consent_answers"]),
            "first_language": p["first_language"], "learn_period": p["learn_period"],
            "topik": p["topik"], "native_korean": p["native_korean"],
            "ineligible": bool(p["ineligible"]),
        },
        "surveys": surveys,
        "sessions": sessions,
    }


@app.delete("/api/admin/participant/{pid}")
async def admin_delete_participant(pid: str, authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    if not db.get_participant(pid):
        raise HTTPException(status_code=404, detail="참여자를 찾을 수 없습니다.")
    db.backup("before_delete")
    db.delete_participant(pid)
    return {"ok": True}


class ParticipantRewardRequest(BaseModel):
    paid: bool


@app.post("/api/admin/participant/{pid}/reward")
async def admin_participant_reward(pid: str, req: ParticipantRewardRequest,
                                   authorization: Optional[str] = Header(default=None)):
    """사례 지급 표시 토글. 체크 시각을 기록하고, 해제하면 지운다."""
    require_admin(authorization)
    if not db.get_participant(pid):
        raise HTTPException(status_code=404, detail="참여자를 찾을 수 없습니다.")
    db.set_reward(pid, time.time() if req.paid else None)
    return {"ok": True}


@app.post("/api/admin/participant/{pid}/unlock")
async def admin_unlock(pid: str, authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    if not db.get_participant(pid):
        raise HTTPException(status_code=404, detail="참여자를 찾을 수 없습니다.")
    db.set_unlock_next(pid, True)
    return {"ok": True}


@app.delete("/api/admin/participant/{pid}/session/{session_no}")
async def admin_delete_session(pid: str, session_no: int,
                               authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    if not db.get_participant(pid):
        raise HTTPException(status_code=404, detail="참여자를 찾을 수 없습니다.")
    db.backup("before_delete")
    deleted = db.delete_sessions_from(pid, session_no)
    if deleted == 0:
        raise HTTPException(status_code=404, detail="해당 쓰기 활동이 없습니다.")
    return {"ok": True, "deleted": deleted}


@app.put("/api/admin/settings")
async def admin_settings(req: SettingsRequest, authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    allowed_int = {"min_gap_days", "post_deadline_hours", "draft_min_chars", "draft_max_chars",
                   "feedback_timeout_secs", "feedback_budget_secs"}
    for k, v in req.settings.items():
        if k in allowed_int:
            db.set_setting(k, str(int(v)))
        elif k == "recruitment_open":
            db.set_setting(k, "1" if v else "0")
        elif k in ("model_name", "expert_code"):
            db.set_setting(k, str(v).strip())
        else:
            raise HTTPException(status_code=422, detail=f"알 수 없는 설정: {k}")
    return {"settings": settings_dict()}


def _csv_response(rows: list[list], filename: str) -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    for r in rows:
        writer.writerow(r)
    data = "\ufeff" + buf.getvalue()  # UTF-8 BOM: 엑셀에서 한글 안 깨짐
    return Response(
        content=data.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/admin/export/consents")
async def export_consents(authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    ids = [i["id"] for i in CONSENT["confirm_items"]]
    rows = [["번호", "전화번호", "동의 일시", *ids, "개인정보 동의", "참여 동의"]]
    for i, p in enumerate(db.list_participants(), 1):
        a = json.loads(p["consent_answers"])
        rows.append([
            i, p["phone"], kst_iso(p["consented_at"]),
            *["예" if a.get(k) else "아니요" for k in ids],
            "예" if a.get("privacy") else "아니요",
            "예" if a.get("agree") else "아니요",
        ])
    return _csv_response(rows, "consents.csv")


@app.get("/api/admin/export/surveys")
async def export_surveys(authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    e_ids = [i["id"] for i in SURVEY["efficacy"]["items"]]
    s_ids = [i["id"] for i in SURVEY["post_extra"]["items"]]
    header = ["전화번호", "설문", "제출 일시", "모국어", "학습 기간", "TOPIK",
              *e_ids, *s_ids]
    rows = [header]
    for sv in db.list_surveys():
        p = db.get_participant(sv["participant_id"])
        a = json.loads(sv["answers"])
        rows.append([
            sv["phone"], sv["kind"], kst_iso(sv["submitted_at"]),
            p["first_language"], p["learn_period"], p["topik"],
            *[a.get(k, "") for k in e_ids],
            *[a.get(k, "") for k in s_ids],
        ])
    return _csv_response(rows, "surveys.csv")


@app.get("/api/admin/export/messages")
async def export_messages(authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    rows = [["전화번호", "활동 회차", "주제", "역할", "종류", "내용", "일시"]]
    for m in db.list_all_messages():
        if m["kind"] == "notice":
            continue
        text = m["learner_text"] if m["role"] == "user" and m["learner_text"] else m["text"]
        rows.append([m["phone"], m["session_no"], m["topic_id"], m["role"], m["kind"],
                     text, kst_iso(m["created_at"])])
    return _csv_response(rows, "messages.csv")


@app.get("/api/admin/experts")
async def admin_experts(authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    return {"responses": [
        {"id": r["id"], "submitted_at": kst_iso(r["submitted_at"]),
         "answers": json.loads(r["answers"])}
        for r in db.list_expert_responses()
    ]}


@app.delete("/api/admin/experts/{rid}")
async def admin_delete_expert(rid: int, authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    db.backup("before_delete")
    if not db.delete_expert_response(rid):
        raise HTTPException(status_code=404, detail="응답을 찾을 수 없습니다.")
    return {"ok": True}


@app.get("/api/admin/export/experts")
async def export_experts(authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    bg_keys = [q["id"] for q in EXPERT["background"]]
    rating_keys = []
    for no in range(1, 7):
        rating_keys += [f"c{no}_{it['id']}" for it in EXPERT["ga_items"]]
        rating_keys += [f"c{no}_ga_open"]
        rating_keys += [f"c{no}_{it['id']}" for it in EXPERT["uc_items"]]
    rating_keys += [it["id"] for it in EXPERT["ea_items"]]
    open_keys = [o["id"] for o in EXPERT["open_items"]] + ["app_hard", "app_reason"]
    rows = [["응답", "제출 일시", *bg_keys, *rating_keys, *open_keys]]
    for i, r in enumerate(db.list_expert_responses(), 1):
        a = json.loads(r["answers"])
        def _cell(v):
            return ", ".join(map(str, v)) if isinstance(v, list) else v
        rows.append([i, kst_iso(r["submitted_at"]),
                     *[_cell(a.get(k, "")) for k in bg_keys],
                     *[_cell(a.get(k, "")) for k in rating_keys],
                     *[_cell(a.get(k, "")) for k in open_keys]])
    return _csv_response(rows, "experts.csv")


class ExpenseRequest(BaseModel):
    category: str
    amount: int
    memo: str = ""
    spent_at: Optional[str] = None  # 'YYYY-MM-DD' (KST). 없으면 지금


EXPENSE_CATEGORIES = ("ai", "etc")  # 수기 입력은 부수 지출만; 사례는 전용 기록에서 자동 집계
LEARNER_REWARD_AMOUNT = 15000  # 학습자 1인 사례 (포스터 고지 금액)


@app.get("/api/admin/expenses")
async def admin_expenses(authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    rows = db.list_expenses()
    totals: dict = {"expert_reward": 0, "learner_reward": 0, "ai": 0, "etc": 0}
    for r in rows:
        totals[r["category"]] = totals.get(r["category"], 0) + r["amount"]
    totals["expert_reward"] += sum(r["amount"] for r in db.list_expert_rewards())
    totals["learner_reward"] += LEARNER_REWARD_AMOUNT * sum(
        1 for pt in db.list_participants() if pt["reward_paid_at"])
    return {
        "expenses": [
            {"id": r["id"], "category": r["category"], "amount": r["amount"],
             "memo": r["memo"], "spent_at": (kst_iso(r["spent_at"]) or "")[:10]}
            for r in rows
        ],
        "totals": totals,
        "total": sum(totals.values()),
    }


@app.post("/api/admin/expenses")
async def admin_add_expense(req: ExpenseRequest, authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    if req.category not in EXPENSE_CATEGORIES:
        raise HTTPException(status_code=422, detail="구분이 올바르지 않습니다.")
    if req.amount <= 0:
        raise HTTPException(status_code=422, detail="금액은 1원 이상이어야 합니다.")
    if req.spent_at:
        try:
            ts = _dt.strptime(req.spent_at, "%Y-%m-%d").replace(tzinfo=_KST).timestamp()
        except ValueError:
            raise HTTPException(status_code=422, detail="일자 형식은 YYYY-MM-DD 입니다.")
    else:
        ts = time.time()
    eid = db.add_expense(req.category, req.amount, req.memo.strip(), ts)
    return {"ok": True, "id": eid}


@app.delete("/api/admin/expenses/{eid}")
async def admin_delete_expense(eid: int, authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    if not db.delete_expense(eid):
        raise HTTPException(status_code=404, detail="항목을 찾을 수 없습니다.")
    return {"ok": True}


class ExpertRewardRequest(BaseModel):
    phone: str
    amount: int = 10000
    memo: str = ""
    paid_at: Optional[str] = None  # 'YYYY-MM-DD' (KST). 없으면 지금


@app.get("/api/admin/expert-rewards")
async def admin_expert_rewards(authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    return {"rewards": [
        {"id": r["id"], "phone": r["phone"], "amount": r["amount"],
         "memo": r["memo"], "paid_at": (kst_iso(r["paid_at"]) or "")[:10]}
        for r in db.list_expert_rewards()
    ]}


@app.post("/api/admin/expert-rewards")
async def admin_add_expert_reward(req: ExpertRewardRequest,
                                  authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    digits = re.sub(r"\D", "", req.phone)
    if not (digits.startswith("01") and 10 <= len(digits) <= 11):
        raise HTTPException(status_code=422, detail="전화번호 형식이 올바르지 않습니다.")
    if req.amount <= 0:
        raise HTTPException(status_code=422, detail="금액은 1원 이상이어야 합니다.")
    if any(r["phone"] == digits for r in db.list_expert_rewards()):
        raise HTTPException(status_code=409, detail="이미 지급 기록이 있는 번호입니다. 중복 지급이 아닌지 확인하세요.")
    if req.paid_at:
        try:
            ts = _dt.strptime(req.paid_at, "%Y-%m-%d").replace(tzinfo=_KST).timestamp()
        except ValueError:
            raise HTTPException(status_code=422, detail="일자 형식은 YYYY-MM-DD 입니다.")
    else:
        ts = time.time()
    rid = db.add_expert_reward(digits, req.amount, req.memo.strip(), ts)
    return {"ok": True, "id": rid}


@app.delete("/api/admin/expert-rewards/{rid}")
async def admin_delete_expert_reward(rid: int, authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    if not db.delete_expert_reward(rid):
        raise HTTPException(status_code=404, detail="항목을 찾을 수 없습니다.")
    return {"ok": True}


_openrouter_credits_cache: dict = {"ts": 0.0, "data": None}


@app.get("/api/admin/openrouter")
async def admin_openrouter(authorization: Optional[str] = Header(default=None)):
    """OpenRouter 크레딧 사용량/잔액 조회 (60초 캐시, 키는 서버에만 둠)."""
    require_admin(authorization)
    if not OPENROUTER_API_KEY:
        return {"available": False}
    now = time.time()
    if _openrouter_credits_cache["data"] is None or now - _openrouter_credits_cache["ts"] > 60:
        def _fetch():
            r = httpx.get(
                "https://openrouter.ai/api/v1/credits",
                headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}"},
                timeout=10.0,
            )
            r.raise_for_status()
            return r.json().get("data") or {}
        try:
            _openrouter_credits_cache["data"] = await asyncio.to_thread(_fetch)
            _openrouter_credits_cache["ts"] = now
        except Exception as e:
            if _openrouter_credits_cache["data"] is None:
                raise HTTPException(status_code=502, detail=f"OpenRouter 조회 실패: {e}")
    d = _openrouter_credits_cache["data"]
    total = float(d.get("total_credits") or 0)
    used = float(d.get("total_usage") or 0)
    return {
        "available": True,
        "total_credits": total,
        "total_usage": used,
        "remaining": total - used,
        "fetched_at": kst_iso(_openrouter_credits_cache["ts"]),
    }


@app.post("/api/admin/backup")
async def admin_backup(authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    dest = db.backup("manual")
    return {"ok": True, "file": dest.name}


@app.post("/api/admin/replace-phones")
async def admin_replace_phones(req: ReplaceRequest, authorization: Optional[str] = Header(default=None)):
    require_admin(authorization)
    if req.confirm != "치환":
        raise HTTPException(status_code=422, detail="확인 문구가 일치하지 않습니다.")
    replaced = db.replace_phones()
    purged = db.purge_backups()  # 전화번호가 담긴 기존 백업도 함께 파기
    db.backup("post_replacement")
    return {"ok": True, "replaced": replaced, "purged_backups": purged}


# ---------------------------------------------------------------------------
# 일일 자동 백업 (서버 프로세스 내 백그라운드 태스크)
# ---------------------------------------------------------------------------

async def daily_backup_loop():
    while True:
        try:
            db.backup("daily")
            # 일일 백업은 최근 14개만 유지
            backups = sorted((BASE / "backups").glob("study_*_daily.db"))
            for old in backups[:-14]:
                old.unlink()
        except Exception as e:
            print(f"[BACKUP ERROR] {e}")
        await asyncio.sleep(24 * 3600)


@app.on_event("startup")
async def on_startup():
    asyncio.create_task(daily_backup_loop())


# ---------------------------------------------------------------------------
# 정적 파일 (React 빌드 결과물, SPA 라우팅)
# ---------------------------------------------------------------------------

DIST = BASE.parent / "frontend" / "dist"
if DIST.exists():
    # 정적 파일은 아래 캐치올이 전부 서빙한다 (/app/, /expert/ 포함).
    # 주의: 빌드 산출물은 /app/ 아래로 나온다 — 리버스 프록시가 /assets를 가로채는 문제 회피.
    @app.get("/{path:path}")
    async def spa(path: str):
        candidate = DIST / path
        if path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(DIST / "index.html"))
