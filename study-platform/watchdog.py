"""학습자 실험 플랫폼 감시견 — cron 매 1분 실행용 단일 파일.

- 서버 생존: 공개 URL(/api/health) 확인. 2회 연속 실패 시 알림, 30분마다 리마인드, 복구 알림.
- 신규 이벤트: 참여자 등록, 사후 설문 제출(완주)을 DB에서 읽어 알림.
- 지연자: 사후 설문 미제출 / 다음 회차 미시작 / 등록 후 1회차 미시작 — (참여자, 사유)당 1회.
- 진행 멈춤: feedback 단계 세션이 10분 이상 무활동이면 알림(서버 재시도 횟수·마지막 오류 포함), 지속 시 15분마다.
- 매일 10:00 KST 요약 1건 (watchdog 생존 확인을 겸함).

앱 서버와 완전 독립: study.db를 읽기 전용(mode=ro)으로만 연다.
알림은 ntfy.sh(JSON publish)로 보내며 전화번호는 항상 마스킹한다.

crontab:
* * * * * flock -n /home/puju/py_playground/study_platform/.watchdog.lock \
  /home/puju/py_playground/.venv/bin/python3 /home/puju/py_playground/study_platform/watchdog.py \
  >> /home/puju/py_playground/study_platform/watchdog.log 2>&1
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
KST = ZoneInfo("Asia/Seoul")

# --- 경로/대상 파라미터화 (환경변수로 재지정; 미설정 시 현재 머신 기본값) ---
# 이전 시 systemd EnvironmentFile 또는 셸 env로만 바꾸면 됨. 기본값은 기존 동작 유지.
#   WATCHDOG_HEALTH_URL  : 앱 헬스체크 URL 전체 (기본 http://127.0.0.1:8600/api/health)
#   WATCHDOG_HEALTH_HOST / WATCHDOG_HEALTH_PORT : URL을 안 줄 때 host/port로 조립
#   WATCHDOG_EXT_URL     : 외부 시점 체크 대상 (빈 값이면 외부 체크 건너뜀)
#   STUDY_DB             : study.db 경로 (기본 <스크립트폴더>/backend/study.db)
#   WATCHDOG_STATE       : 상태 파일 경로 (기본 <스크립트폴더>/watchdog_state.json)
#   NTFY_TOPIC           : env 우선, 없으면 ~/.env 에서 읽음
# NAT 헤어핀 때문에 이 머신에서 공개 도메인 직접 접근은 불가 → 로컬 포트를 본다.
_HEALTH_HOST = os.environ.get("WATCHDOG_HEALTH_HOST", "127.0.0.1")
_HEALTH_PORT = os.environ.get("WATCHDOG_HEALTH_PORT", "8600")
HEALTH_URL = os.environ.get("WATCHDOG_HEALTH_URL", f"http://{_HEALTH_HOST}:{_HEALTH_PORT}/api/health")
NTFY_URL = os.environ.get("WATCHDOG_NTFY_URL", "https://ntfy.sh")
DB_PATH = Path(os.environ.get("STUDY_DB", HERE / "backend" / "study.db"))
STATE_PATH = Path(os.environ.get("WATCHDOG_STATE", HERE / "watchdog_state.json"))

# 외부 시점 체크 대상(공개 도메인). 빈 문자열이면 외부 체크를 건너뛴다.
EXT_URL = os.environ.get("WATCHDOG_EXT_URL", "https://chat.example.org/api/health")
EXT_CHECK_EVERY = 10 * 60          # 외부 체크 주기(초). check-host.net 무리하지 않게
HEALTH_FAILS_BEFORE_ALERT = 2      # 연속 실패 몇 회부터 다운으로 판단
REMIND_EVERY_SECS = 30 * 60        # 다운 지속 리마인드 간격
STALL_AFTER_SECS = 10 * 60         # feedback 단계 무활동 → 멈춤 의심
STALL_REMIND_SECS = 15 * 60        # 멈춤 지속 시 재알림 간격
STALL_MAX_AGE_SECS = 3 * 86400     # 이보다 오래 멈춘 세션은 이탈로 보고 알리지 않음(서버 자동 재개 범위와 동일)
START_DELAY_SECS = 48 * 3600       # 등록 후 1회차 미시작 기준
NEXT_GRACE_DAYS = 2                # 다음 회차 열린 뒤 미시작 유예(일)
DIGEST_HOUR_KST = 10
SESSION_COUNT = 3


def log(msg: str) -> None:
    print(f"[{datetime.now(KST).strftime('%m-%d %H:%M')}] {msg}", flush=True)


def load_topic() -> str | None:
    """NTFY_TOPIC을 얻는다: 환경변수 우선, 없으면 ~/.env에서 읽는다."""
    t = os.environ.get("NTFY_TOPIC")
    if t:
        return t
    env = Path.home() / ".env"
    try:
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("NTFY_TOPIC="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return None


TOPIC = load_topic()


def notify(title: str, message: str, priority: int = 3, tags: list[str] | None = None) -> bool:
    """ntfy JSON publish. 성공 여부 반환 — 실패 시 호출부가 '알림 완료' 기록을 남기지 않게."""
    if not TOPIC:
        return False
    body = json.dumps({
        "topic": TOPIC, "title": title, "message": message,
        "priority": priority, "tags": tags or [],
    }).encode("utf-8")
    req = urllib.request.Request(NTFY_URL, data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            ok = 200 <= r.status < 300
    except Exception as e:
        log(f"ntfy 전송 실패: {e}")
        return False
    log(f"알림: {title} — {message.splitlines()[0] if message else ''}")
    return ok


def mask(phone: str) -> str:
    """전화번호 마스킹. 치환된 참여 코드(P01 등)는 그대로."""
    if phone and phone[0].upper() == "P" and len(phone) <= 4:
        return phone
    if phone and len(phone) >= 8 and phone.isdigit():
        return f"{phone[:3]}-****-{phone[-4:]}"
    return "(번호 비공개)"


def load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def fmt_ago(secs: float) -> str:
    if secs < 3600:
        return f"{int(secs // 60)}분"
    if secs < 86400:
        return f"{int(secs // 3600)}시간"
    return f"{secs / 86400:.1f}일"


# ---------------------------------------------------------------------------
# 1) 서버 생존
# ---------------------------------------------------------------------------

def check_health(state: dict) -> None:
    h = state.setdefault("health", {"fails": 0, "down_since": None, "alerted": False, "last_remind": 0})
    ok = False
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=10) as r:
            ok = r.status == 200
    except Exception:
        ok = False

    now = time.time()
    if ok:
        if h.get("alerted"):
            mins = fmt_ago(now - (h.get("down_since") or now))
            notify("🟢 서버 복구", f"플랫폼 서버(8600) 응답 재개 (다운 {mins} 만에 복구)", 3, ["white_check_mark"])
        state["health"] = {"fails": 0, "down_since": None, "alerted": False, "last_remind": 0}
        return

    h["fails"] = h.get("fails", 0) + 1
    if h["fails"] == 1:
        h["down_since"] = now
    log(f"health 실패 {h['fails']}회 연속")
    if not h.get("alerted") and h["fails"] >= HEALTH_FAILS_BEFORE_ALERT:
        since = datetime.fromtimestamp(h["down_since"], KST).strftime("%H:%M")
        if notify("🔴 서버 다운", f"플랫폼 서버(8600) {h['fails']}분째 응답 없음 ({since}부터).\n"
                  "tmux server 세션을 확인하세요.", 5, ["rotating_light"]):
            h["alerted"] = True
            h["last_remind"] = now
    elif h.get("alerted") and now - h.get("last_remind", 0) >= REMIND_EVERY_SECS:
        mins = fmt_ago(now - (h.get("down_since") or now))
        since = datetime.fromtimestamp(h["down_since"], KST).strftime("%H:%M")
        if notify("🔴 서버 다운 지속", f"{mins}째 응답 없음 ({since}부터)", 4, ["rotating_light"]):
            h["last_remind"] = now


def check_external(state: dict, local_ok: bool) -> None:
    """외부 시점 체크: NAT 헤어핀 때문에 이 머신에서 공개 도메인을 직접 볼 수 없어
    check-host.net 노드 1곳을 빌려 확인한다. 로컬은 정상인데 외부만 안 되면
    라우터 포트포워딩/DDNS/ISP 문제 (2026-09-14 아침 참여자 접속 불가 신고 계기)."""
    if not EXT_URL:
        return  # 외부 체크 비활성 (WATCHDOG_EXT_URL 미설정/빈 값)
    e = state.setdefault("ext", {"fails": 0, "alerted": False, "last": 0, "down_since": None})
    now = time.time()
    if not local_ok or now - e.get("last", 0) < EXT_CHECK_EVERY:
        return  # 로컬이 죽었으면 그쪽 알림이 우선 — 외부 체크는 보류
    e["last"] = now

    ok = None  # None = 판정 보류(체크 서비스 문제)
    try:
        q = urllib.parse.quote(EXT_URL, safe="")
        # check-host.net은 파이썬 기본 UA를 403으로 막는다 → curl UA 사용
        hdrs = {"Accept": "application/json", "User-Agent": "curl/8.5.0"}
        req = urllib.request.Request(
            f"https://check-host.net/check-http?host={q}&max_nodes=1", headers=hdrs)
        rid = json.load(urllib.request.urlopen(req, timeout=15)).get("request_id")
        if rid:
            time.sleep(8)  # 노드 결과 대기
            res = json.load(urllib.request.urlopen(urllib.request.Request(
                f"https://check-host.net/check-result/{rid}", headers=hdrs), timeout=15))
            vals = [v for v in res.values() if v]
            if vals and vals[0]:
                r0 = vals[0][0]
                ok = bool(r0 and r0[0] == 1 and str(r0[3]) == "200")
    except Exception as ex:
        log(f"외부 체크 서비스 오류(판정 보류): {ex}")
    if ok is None:
        return

    if ok:
        if e.get("alerted"):
            mins = fmt_ago(now - (e.get("down_since") or now))
            notify("🌐 외부 접속 복구", f"chat.example.org 외부에서 다시 접속됨 (불가 {mins})", 3,
                   ["white_check_mark"])
        state["ext"] = {"fails": 0, "alerted": False, "last": now, "down_since": None}
        return
    e["fails"] = e.get("fails", 0) + 1
    if e["fails"] == 1:
        e["down_since"] = now
    log(f"외부 체크 실패 {e['fails']}회 연속")
    if not e.get("alerted") and e["fails"] >= 2:
        if notify("🌐 외부 접속 불가", "로컬 서버는 정상인데 외부에서 chat.example.org 접속이 안 됩니다.\n"
                  "라우터 포트포워딩·DDNS·ISP를 확인하세요.", 5, ["globe_with_meridians", "rotating_light"]):
            e["alerted"] = True


# ---------------------------------------------------------------------------
# 2~4) DB 기반 점검 (읽기 전용)
# ---------------------------------------------------------------------------

def next_open_ts(last_completed: float, gap_days: int) -> float:
    """app.py의 next_session_open_at와 동일: 완료일 + gap일의 KST 자정."""
    if gap_days <= 0:
        return last_completed
    d = datetime.fromtimestamp(last_completed, KST).date() + timedelta(days=gap_days)
    return datetime(d.year, d.month, d.day, tzinfo=KST).timestamp()


def check_db(state: dict, first_run: bool) -> None:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    now = time.time()
    notified = state.setdefault("notified", {})

    settings = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings")}
    gap_days = int(settings.get("min_gap_days", "2"))
    deadline_h = int(settings.get("post_deadline_hours", "24"))

    participants = [dict(r) for r in conn.execute(
        "SELECT * FROM participants ORDER BY created_at ASC")]
    active = [p for p in participants if not p["withdrawn"] and not p["ineligible"]]
    posts = [dict(r) for r in conn.execute(
        "SELECT s.*, p.phone FROM surveys s JOIN participants p ON p.id = s.participant_id "
        "WHERE s.kind = 'post' ORDER BY s.submitted_at ASC")]
    sessions = [dict(r) for r in conn.execute(
        "SELECT s.*, p.phone, p.withdrawn FROM sessions s "
        "JOIN participants p ON p.id = s.participant_id")]
    by_pid: dict[str, list[dict]] = {}
    for s in sessions:
        by_pid.setdefault(s["participant_id"], []).append(s)

    # --- 신규 참여자 / 완주 (첫 실행은 기준 시각만 기록하고 소급 알림 없음) ---
    last_p = state.get("last_participant_ts", 0.0)
    last_post = state.get("last_post_ts", 0.0)
    if first_run:
        state["last_participant_ts"] = max([p["created_at"] for p in participants], default=0.0)
        state["last_post_ts"] = max([s["submitted_at"] for s in posts], default=0.0)
    else:
        new_p = [p for p in participants if p["created_at"] > last_p]
        if new_p:
            lines = [f"{mask(p['phone'])} 등록" for p in new_p]
            if notify("🙋 새 참여자", "\n".join(lines) + f"\n(전체 {len(participants)}명)", 3, ["wave"]):
                state["last_participant_ts"] = max(p["created_at"] for p in new_p)
        new_post = [s for s in posts if s["submitted_at"] > last_post]
        if new_post:
            lines = [f"{mask(s['phone'])} 사후 설문 제출" for s in new_post]
            if notify("🎉 완주", "\n".join(lines) + f" (완주 {len(posts)}명) — 상품권 지급 대상", 4, ["tada"]):
                state["last_post_ts"] = max(s["submitted_at"] for s in new_post)

    # --- 전문가 설문 제출 (익명: 건수와 시각만) ---
    experts = [dict(r) for r in conn.execute(
        "SELECT id, submitted_at FROM expert_responses ORDER BY submitted_at ASC")]
    if first_run or "last_expert_ts" not in state:
        state["last_expert_ts"] = max([e["submitted_at"] for e in experts], default=0.0)
    else:
        new_e = [e for e in experts if e["submitted_at"] > state["last_expert_ts"]]
        if new_e:
            if notify("🧑‍🏫 전문가 설문 제출", f"새 응답 {len(new_e)}건 (누적 {len(experts)}건)", 4, ["mortar_board"]):
                state["last_expert_ts"] = max(e["submitted_at"] for e in new_e)

    # --- 지연자 ---
    post_pids = {s["participant_id"] for s in posts}
    delays: list[tuple[str, str]] = []  # (dedup key, 설명)
    for p in active:
        pid, who = p["id"], mask(p["phone"])
        mine = sorted(by_pid.get(pid, []), key=lambda s: s["session_no"])
        done = [s for s in mine if s["stage"] == "done"]
        in_progress = [s for s in mine if s["stage"] != "done"]
        if len(done) >= SESSION_COUNT and pid not in post_pids:
            last = max(s["completed_at"] for s in done)
            if now > last + deadline_h * 3600:
                delays.append((f"post:{pid}", f"{who} — 사후 설문 미제출 {fmt_ago(now - last)}째"))
        elif done and not in_progress and len(done) < SESSION_COUNT:
            last = max(s["completed_at"] for s in done)
            opened = next_open_ts(last, gap_days)
            if p["unlock_next"]:
                opened = last
            if now > opened + NEXT_GRACE_DAYS * 86400:
                delays.append((f"next{len(done) + 1}:{pid}",
                               f"{who} — {len(done) + 1}회차 미시작 (열린 지 {fmt_ago(now - opened)})"))
        elif not mine and now > p["created_at"] + START_DELAY_SECS:
            delays.append((f"start:{pid}", f"{who} — 등록 후 {fmt_ago(now - p['created_at'])}째 1회차 미시작"))

    fresh = [(k, d) for k, d in delays if k not in notified]
    if fresh:
        body = "\n".join(d for _, d in fresh)
        if notify(f"⏰ 지연 {len(fresh)}명", body, 3, ["alarm_clock"]):
            for k, _ in fresh:
                notified[k] = datetime.now(KST).isoformat(timespec="minutes")
    # 해소된 지연은 dedup 기록을 지워 재발 시 다시 알림
    current_keys = {k for k, _ in delays}
    for k in [k for k in notified if k.split(":")[0] in ("post", "start") or k.startswith("next")]:
        if k not in current_keys and not k.startswith("stall:"):
            del notified[k]

    # --- 진행 멈춤 (feedback 단계 무활동) ---
    # 생성은 서버 백그라운드 작업이 맡으므로(2026-10-06) 멈춤 = 상류 API 연속 실패.
    # feedback_jobs가 있으면 시도 횟수·마지막 오류를 함께 알리고, 지속되면 15분마다 다시 알린다.
    for s in sessions:
        if s["stage"] != "feedback" or s["withdrawn"]:
            continue
        row = conn.execute("SELECT MAX(created_at) AS t FROM messages WHERE session_id = ?",
                           (s["id"],)).fetchone()
        last_act = row["t"] or s["draft_at"] or s["started_at"]
        key = f"stall:{s['id']}"
        if now - last_act > STALL_MAX_AGE_SECS:
            continue  # 며칠째 버려진 세션(예: 9/12 이탈)은 멈춤이 아니라 이탈 — 매번 알리지 않음
        if now - last_act > STALL_AFTER_SECS:
            prev = notified.get(key)
            try:
                prev_ts = datetime.fromisoformat(prev).timestamp() if prev else 0.0
            except ValueError:
                prev_ts = 0.0
            if prev and now - prev_ts < STALL_REMIND_SECS:
                continue
            total = len(json.loads(s["chunks"] or "[]"))
            job = None
            try:
                job = conn.execute("SELECT * FROM feedback_jobs WHERE session_id = ?",
                                   (s["id"],)).fetchone()
            except sqlite3.OperationalError:
                pass  # 구버전 DB(표 없음)
            msg = (f"{mask(s['phone'])} · {s['session_no']}회차 피드백 "
                   f"{s['next_chunk']}/{total}에서 {fmt_ago(now - last_act)}째 멈춤")
            if job:
                err = (job["last_error"] or "").splitlines()[0][:120] if job["last_error"] else "(없음)"
                msg += (f"\n서버가 계속 재시도 중: 연속 실패 {job['attempts']}회 / 누적 {job['total_attempts']}회"
                        f"\n마지막 오류: {err}")
                if job["status"] != "running":
                    msg += f"\n작업 상태 {job['status']} — 서버 재시작 필요할 수 있음"
            else:
                msg += " — gemma 무응답 또는 이탈. 서버 로그 확인 필요."
            if notify("⚠️ 진행 멈춤" + (" 지속" if prev else " 의심"), msg, 4, ["warning"]):
                notified[key] = datetime.now(KST).isoformat(timespec="minutes")
        elif key in notified:
            del notified[key]  # 다시 움직이면 해제 (재정지 시 재알림)

    # --- 아침 다이제스트 (생존 신호 겸용) ---
    today = datetime.now(KST).strftime("%Y-%m-%d")
    if datetime.now(KST).hour >= DIGEST_HOUR_KST and state.get("last_digest") != today:
        body = f"참여 {len(active)}명 · 완주 {len(posts)}명 · 지연 {len(delays)}명"
        if delays:
            body += "\n" + "\n".join(d for _, d in delays)
        if notify("📋 아침 요약", body, 2, ["clipboard"]):
            state["last_digest"] = today

    conn.close()


def main() -> None:
    if not TOPIC:
        log("NTFY_TOPIC이 ~/.env에 없습니다 — 알림 불가")
        sys.exit(0)
    state = load_state()
    first_run = not state
    check_health(state)
    check_external(state, local_ok=state.get("health", {}).get("fails", 0) == 0)
    if DB_PATH.exists():
        try:
            check_db(state, first_run)
        except sqlite3.OperationalError as e:
            log(f"DB 접근 실패(이번 분은 건너뜀): {e}")
    else:
        log(f"DB 없음: {DB_PATH}")
    if first_run:
        notify("🐶 watchdog 시작", "감시를 시작했습니다. 매분 서버·DB를 확인하고, "
               f"매일 {DIGEST_HOUR_KST}:00에 요약을 보냅니다.", 3, ["dog"])
    save_state(state)


if __name__ == "__main__":
    main()
