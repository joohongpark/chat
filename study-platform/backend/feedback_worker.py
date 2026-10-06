"""백그라운드 피드백 생성 작업자.

초고가 제출되면 세션당 스레드 하나가 남은 문장을 순서대로 생성해 DB에 기록한다.
생성 책임이 서버에 있으므로 참여자가 화면을 닫거나 연결이 끊겨도 생성은 계속되고,
실패하면 포기하지 않고 지수 백오프로 계속 재시도한다(2026-10-06 상류 API 장애 대응).

- 기록은 db.commit_chunk_feedback()이 원자적으로 수행한다(같은 문장 중복 기록·건너뜀 방지).
- 공급자 라우팅: OpenRouter 엔드포인트 통계(5분 캐시)로 정상 공급자만 bf16 우선 정렬하고,
  연속 실패 시 순서를 회전하다가 3회부터는 지연 기준 정렬(sort=latency)로 넘어간다.
- 시도마다 feedback_attempts에 공급자·지연·오류를 남긴다(인프라 장애 보고 근거).
- 서버 재시작 시 resume_all()이 stage=feedback 세션을 모두 재개한다.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable, Optional

import httpx

import db
from rag import get_rag_examples

# app.py가 init()으로 주입하는 설정
_cfg: dict[str, Any] = {}

_jobs: dict[str, threading.Thread] = {}
_jobs_lock = threading.Lock()
_stop = threading.Event()

# 공급자 통계 캐시
STATS_TTL_SECS = 300
_stats: dict[str, Any] = {"ts": 0.0, "order": [], "ignore": [], "ok": False}
_stats_lock = threading.Lock()

# 연속 실패 n회째의 대기 시간(초). 이후는 마지막 값 유지.
BACKOFF_SECS = [3, 6, 12, 24, 45]
# 통계 기반 후보 기준
MAX_P75_LATENCY_MS = 6000
MIN_UPTIME_30M = 90.0
MAX_ORDER = 5
# 재시작 시 자동 재개할 미완료 세션의 최대 나이(일). 더 오래된 것은 참여자가 다시 열 때만 재개.
RESUME_MAX_AGE_DAYS = 3


def init(*, openrouter_key: Optional[str], google_client, genai_types, system_instruction: str,
         user_template: str, decoding: dict, topics: list[dict], settings_fn: Callable[[], dict],
         max_turns: int) -> None:
    _cfg.update(openrouter_key=openrouter_key, google_client=google_client, genai_types=genai_types,
                system_instruction=system_instruction, user_template=user_template,
                decoding=decoding, topics=topics, settings_fn=settings_fn, max_turns=max_turns)


# ---------------------------------------------------------------------------
# OpenRouter 공급자 통계 → 라우팅
# ---------------------------------------------------------------------------

def _refresh_stats(model_name: str) -> None:
    now = time.time()
    with _stats_lock:
        if now - _stats["ts"] < STATS_TTL_SECS:
            return
        _stats["ts"] = now  # 실패해도 TTL 동안 재조회하지 않음(조회 폭주 방지)
    key = _cfg.get("openrouter_key")
    try:
        r = httpx.get(f"https://openrouter.ai/api/v1/models/google/{model_name}/endpoints",
                      headers={"Authorization": f"Bearer {key}"}, timeout=8.0)
        r.raise_for_status()
        eps = (r.json().get("data") or {}).get("endpoints") or []
    except Exception as e:
        print(f"[ROUTING] 공급자 통계 조회 실패(이전 값 유지): {e}")
        return

    def slug(e: dict) -> str:
        return (e.get("tag") or "").split("/")[0] or (e.get("provider_name") or "").lower()

    def p(d: Any, k: str) -> float:
        return float(d.get(k) or 0) if isinstance(d, dict) else float(d or 0)

    healthy: list[tuple[tuple, str]] = []
    status_by_slug: dict[str, list[int]] = {}
    for e in eps:
        s = slug(e)
        if not s:
            continue
        status_by_slug.setdefault(s, []).append(int(e.get("status") or 0))
        lat, up = e.get("latency_last_30m") or {}, float(e.get("uptime_last_30m") or 0)
        if int(e.get("status") or 0) < 0 or up < MIN_UPTIME_30M or p(lat, "p75") > MAX_P75_LATENCY_MS:
            continue
        is_bf16 = (e.get("quantization") or "").lower() == "bf16"
        healthy.append(((0 if is_bf16 else 1, p(lat, "p50")), s))
    order: list[str] = []
    for _, s in sorted(healthy):
        if s not in order:
            order.append(s)
    ignore = [s for s, sts in status_by_slug.items() if sts and all(x < 0 for x in sts)]
    with _stats_lock:
        _stats.update(order=order[:MAX_ORDER], ignore=ignore, ok=bool(order))
    print(f"[ROUTING] 공급자 통계 갱신: order={order[:MAX_ORDER]} ignore={ignore}")


def provider_routing(model_name: str, consecutive_fails: int) -> dict:
    """현재 시도에 쓸 OpenRouter provider 설정."""
    _refresh_stats(model_name)
    with _stats_lock:
        order, ignore, ok = list(_stats["order"]), list(_stats["ignore"]), _stats["ok"]
    if not ok:
        order = ["crusoe", "novita"]  # 통계 없을 때의 기본 선호(bf16)
    routing: dict = {"allow_fallbacks": True}
    if ignore:
        routing["ignore"] = ignore
    if consecutive_fails >= 3 or not order:
        routing["sort"] = "latency"  # 선호를 버리고 지금 가장 빠른 곳
    else:
        k = consecutive_fails % len(order)  # 실패할 때마다 선두를 뒤로 보낸다
        routing["order"] = order[k:] + order[:k]
    return routing


# ---------------------------------------------------------------------------
# 1회 생성 (OpenRouter → Google 폴백), 시도 기록
# ---------------------------------------------------------------------------

def _call_openrouter(msgs: list[dict], use_system: bool, model_name: str, timeout: float,
                     routing: dict) -> tuple[str, str]:
    body = {
        "model": f"google/{model_name}",
        "messages": ([{"role": "system", "content": _cfg["system_instruction"]}] if use_system else [])
        + [{"role": "assistant" if m["role"] == "model" else "user", "content": m["text"]} for m in msgs],
        "temperature": _cfg["decoding"]["temperature"],
        "top_p": _cfg["decoding"]["top_p"],
        "max_tokens": _cfg["decoding"]["max_tokens"],
        "provider": routing,
    }
    r = httpx.post("https://openrouter.ai/api/v1/chat/completions",
                   headers={"Authorization": f"Bearer {_cfg['openrouter_key']}"},
                   json=body, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    if "error" in data:  # OpenRouter는 일부 오류를 200 본문으로 반환
        raise ValueError(str(data["error"])[:200])
    text = (data["choices"][0]["message"]["content"] or "").strip()
    if not text:
        raise ValueError("빈 응답")
    return text, f"openrouter:{data.get('provider') or 'unknown'}"


def _call_google(msgs: list[dict], use_system: bool, model_name: str, timeout: float) -> tuple[str, str]:
    types = _cfg["genai_types"]
    client = _cfg["google_client"]
    contents = [types.Content(role=m["role"], parts=[types.Part(text=m["text"])]) for m in msgs]
    response = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=_cfg["system_instruction"] if use_system else None,
            temperature=_cfg["decoding"]["temperature"],
            top_p=_cfg["decoding"]["top_p"],
            max_output_tokens=_cfg["decoding"]["max_tokens"],
            # Google API는 최소 10초 데드라인을 요구
            http_options=types.HttpOptions(timeout=max(10_500, int(timeout * 1000))),
        ),
    )
    text = (response.text or "").strip()
    if not text:
        raise ValueError("빈 응답")
    return text, "google"


def generate_once(sid: str, chunk_index: int, learner_text: str, topic_ko: str,
                  consecutive_fails: int) -> tuple[str, str, str, str]:
    """문장 하나를 1회 생성. (feedback, provider, user_message, rag_examples) 반환, 실패 시 예외."""
    rag_examples = get_rag_examples(learner_text)
    user_message = (
        _cfg["user_template"]
        .replace("{{learner_text}}", learner_text)
        .replace("{{rag_examples}}", rag_examples)
        .replace("{{task_topic}}", topic_ko or "(없음)")
    )
    turns = [m for m in db.get_messages(sid) if m["kind"] in ("chunk", "feedback")]
    history = turns[-_cfg["max_turns"]:]
    msgs = [{"role": t["role"], "text": t["text"]} for t in history]
    msgs.append({"role": "user", "text": user_message})

    s = _cfg["settings_fn"]()
    model_name = s["model_name"]
    timeout = float(max(10, s["feedback_timeout_secs"]))
    use_system = not model_name.lower().startswith("gemma")
    if not use_system and msgs:  # Gemma는 system 미지원 → 첫 user 메시지 앞에 접어 넣음(내용 불변)
        msgs[0] = {"role": msgs[0]["role"], "text": _cfg["system_instruction"] + "\n\n" + msgs[0]["text"]}

    print(f"[FEEDBACK] session={sid} chunk={chunk_index} model={model_name} history={len(history)} "
          f"fails={consecutive_fails} text={learner_text!r}")
    last_err: Optional[Exception] = None

    if _cfg.get("openrouter_key"):
        routing = provider_routing(model_name, consecutive_fails)
        t0 = time.time()
        try:
            text, provider = _call_openrouter(msgs, use_system, model_name, timeout, routing)
            db.add_feedback_attempt(sid, chunk_index, "openrouter", provider, True, None,
                                    int((time.time() - t0) * 1000), t0)
            print(f"[FEEDBACK] openrouter 경유 provider={provider.split(':', 1)[-1]} routing={routing}")
            return text, provider, user_message, rag_examples
        except Exception as e:
            last_err = e
            db.add_feedback_attempt(sid, chunk_index, "openrouter", None, False, f"{type(e).__name__}: {e}",
                                    int((time.time() - t0) * 1000), t0)
            print(f"[FEEDBACK ERROR] openrouter: {e} (routing={routing})")

    if _cfg.get("google_client"):
        t0 = time.time()
        try:
            text, provider = _call_google(msgs, use_system, model_name, timeout)
            db.add_feedback_attempt(sid, chunk_index, "google", provider, True, None,
                                    int((time.time() - t0) * 1000), t0)
            print("[FEEDBACK] google 폴백 사용")
            return text, provider, user_message, rag_examples
        except Exception as e:
            last_err = e
            db.add_feedback_attempt(sid, chunk_index, "google", None, False, f"{type(e).__name__}: {e}",
                                    int((time.time() - t0) * 1000), t0)
            print(f"[FEEDBACK ERROR] google: {e}")

    raise RuntimeError(f"{type(last_err).__name__}: {last_err}" if last_err else "사용 가능한 피드백 API가 없습니다.")


# ---------------------------------------------------------------------------
# 세션 작업 스레드
# ---------------------------------------------------------------------------

def _topic_ko(topic_id: str) -> str:
    return next((t["title"]["ko"] for t in _cfg["topics"] if t["id"] == topic_id), "")


def _run(sid: str) -> None:
    fails = 0
    try:
        while not _stop.is_set():
            sess = db.get_session_by_id(sid)
            if not sess or sess["stage"] != "feedback":
                break  # 완료되었거나 삭제됨
            chunks = json.loads(sess["chunks"] or "[]")
            idx = sess["next_chunk"]
            if idx >= len(chunks):
                db.set_session_stage(sid, "chat")
                break
            try:
                text, provider, user_message, rag_examples = generate_once(
                    sid, idx, chunks[idx], _topic_ko(sess["topic_id"]), fails)
                db.commit_chunk_feedback(sid, idx, user_message, chunks[idx], rag_examples, text, provider)
                fails = 0
                db.upsert_feedback_job(sid, "running", attempts=0, total_attempts_add=1,
                                       last_error=None, touch_attempt=True)
            except Exception as e:
                fails += 1
                db.upsert_feedback_job(sid, "running", attempts=fails, total_attempts_add=1,
                                       last_error=str(e)[:300], touch_attempt=True)
                delay = BACKOFF_SECS[min(fails, len(BACKOFF_SECS)) - 1]
                print(f"[FEEDBACK] session={sid} 연속 실패 {fails}회 — {delay}초 뒤 재시도")
                _stop.wait(delay)
        db.upsert_feedback_job(sid, "stopped" if _stop.is_set() else "done")
    except Exception as e:  # 예기치 못한 오류: 작업 종료를 기록만 하고 스레드를 정리
        print(f"[FEEDBACK] session={sid} 작업자 비정상 종료: {e!r}")
        try:
            db.upsert_feedback_job(sid, "stopped", last_error=f"worker crash: {e!r}"[:300])
        except Exception:
            pass
    finally:
        with _jobs_lock:
            if _jobs.get(sid) is threading.current_thread():
                del _jobs[sid]


def ensure_job(sid: str) -> None:
    """세션의 생성 작업이 돌고 있지 않으면 시작한다(멱등)."""
    with _jobs_lock:
        t = _jobs.get(sid)
        if t and t.is_alive():
            return
        t = threading.Thread(target=_run, args=(sid,), name=f"feedback-{sid[:8]}", daemon=True)
        _jobs[sid] = t
        db.upsert_feedback_job(sid, "running")
        t.start()


def is_running(sid: str) -> bool:
    with _jobs_lock:
        t = _jobs.get(sid)
        return bool(t and t.is_alive())


def job_info(sid: str) -> Optional[dict]:
    """API 응답용 작업 상태(없으면 None)."""
    j = db.get_feedback_job(sid)
    if not j:
        return None
    return {
        "status": j["status"], "alive": is_running(sid),
        "attempts": j["attempts"], "total_attempts": j["total_attempts"],
        "last_error": j["last_error"], "last_attempt_at": j["last_attempt_at"],
        "updated_at": j["updated_at"],
    }


def wait_progress(sid: str, next_chunk: int, timeout: float) -> Optional[dict]:
    """next_chunk가 전진하거나 stage가 바뀔 때까지 최대 timeout초 대기 후 세션 반환(구형 프런트 호환)."""
    deadline = time.time() + timeout
    while True:
        sess = db.get_session_by_id(sid)
        if not sess or sess["stage"] != "feedback" or sess["next_chunk"] != next_chunk:
            return sess
        if time.time() >= deadline:
            return sess
        time.sleep(0.5)


def resume_all() -> int:
    """서버 시작 시 미완료 세션 전부 재개."""
    n = 0
    cutoff = time.time() - RESUME_MAX_AGE_DAYS * 86400
    for s in db.list_feedback_sessions():
        if (s.get("draft_at") or s.get("started_at") or 0) < cutoff:
            continue  # 오래전에 버려진 세션은 참여자가 돌아올 때(GET /api/session) 재개
        ensure_job(s["id"])
        n += 1
    if n:
        print(f"[FEEDBACK] 미완료 세션 {n}건 생성 재개")
    return n


def shutdown() -> None:
    _stop.set()
