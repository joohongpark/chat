"""학습자 실험 플랫폼 SQLite 저장 모듈 (study.db).

participants / surveys / sessions / messages / tokens / settings /
feedback_jobs / feedback_attempts 테이블을 관리한다.
모든 공개 함수는 threading.Lock()으로 보호된다.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None
_db_path: Path | None = None
_backup_dir: Path | None = None

DEFAULT_SETTINGS = {
    "min_gap_days": "2",          # 쓰기 활동 간 최소 간격(달력일). 0이면 제한 없음
    "post_deadline_hours": "24",  # 사후 설문 권장 마감(시간). 소프트 마감
    "recruitment_open": "1",      # 0이면 신규 등록 차단
    "draft_min_chars": "30",      # 초고 소프트 검증 하한(글자 수)
    "draft_max_chars": "800",     # 초고 소프트 검증 상한(글자 수)
    "model_name": "gemma-4-31b-it",
    "expert_code": "2026",        # 전문가 설문 접속 코드. 빈 문자열이면 코드 없이 접속 가능
    "feedback_timeout_secs": "30",   # gemma API 호출 1회 제한(초). 행 걸린 요청을 끊는다
    "feedback_budget_secs": "180",   # 프런트 피드백 재시도 총 예산(초). 초과 시 사과 안내
}


def init_db(db_path: str | Path, backup_dir: str | Path) -> None:
    global _conn, _db_path, _backup_dir
    _db_path = Path(db_path)
    _backup_dir = Path(backup_dir)
    _backup_dir.mkdir(parents=True, exist_ok=True)
    _conn = sqlite3.connect(str(db_path), check_same_thread=False)
    _conn.row_factory = sqlite3.Row
    with _lock:
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA foreign_keys=ON")
        _conn.executescript("""
            CREATE TABLE IF NOT EXISTS participants (
                id              TEXT PRIMARY KEY,
                phone           TEXT UNIQUE NOT NULL,
                consent_answers TEXT NOT NULL,
                consented_at    REAL NOT NULL,
                lang            TEXT NOT NULL DEFAULT 'ko',
                first_language  TEXT,
                learn_period    TEXT,
                topik           TEXT,
                native_korean   INTEGER,
                background_at   REAL,
                ineligible      INTEGER NOT NULL DEFAULT 0,
                withdrawn       INTEGER NOT NULL DEFAULT 0,
                phone_replaced  INTEGER NOT NULL DEFAULT 0,
                created_at      REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS surveys (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                participant_id  TEXT NOT NULL,
                kind            TEXT NOT NULL,
                answers         TEXT NOT NULL,
                submitted_at    REAL NOT NULL,
                UNIQUE (participant_id, kind),
                FOREIGN KEY (participant_id) REFERENCES participants(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS sessions (
                id              TEXT PRIMARY KEY,
                participant_id  TEXT NOT NULL,
                session_no      INTEGER NOT NULL,
                topic_id        TEXT NOT NULL,
                stage           TEXT NOT NULL DEFAULT 'draft',
                started_at      REAL NOT NULL,
                draft_at        REAL,
                completed_at    REAL,
                UNIQUE (participant_id, session_no),
                FOREIGN KEY (participant_id) REFERENCES participants(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS messages (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id      TEXT NOT NULL,
                role            TEXT NOT NULL,
                kind            TEXT NOT NULL,
                learner_text    TEXT,
                rag_examples    TEXT,
                text            TEXT NOT NULL,
                created_at      REAL NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tokens (
                token           TEXT PRIMARY KEY,
                participant_id  TEXT NOT NULL,
                created_at      REAL NOT NULL,
                FOREIGN KEY (participant_id) REFERENCES participants(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS settings (
                key             TEXT PRIMARY KEY,
                value           TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS expert_responses (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                answers         TEXT NOT NULL,
                submitted_at    REAL NOT NULL
            );
        """)
        for ddl in (
            "ALTER TABLE participants ADD COLUMN unlock_next INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE sessions ADD COLUMN chunks TEXT",
            "ALTER TABLE sessions ADD COLUMN next_chunk INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE messages ADD COLUMN provider TEXT",  # 피드백 생성 인프라(openrouter/google) 기록
            "ALTER TABLE participants ADD COLUMN reward_paid_at REAL",  # 사례 지급 표시(관리자 체크)
        ):
            try:
                _conn.execute(ddl)
            except sqlite3.OperationalError:
                pass  # 이미 있음
        _conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                category    TEXT NOT NULL,
                amount      INTEGER NOT NULL,
                memo        TEXT NOT NULL DEFAULT '',
                spent_at    REAL NOT NULL
            )
        """)
        _conn.execute("""
            CREATE TABLE IF NOT EXISTS feedback_jobs (
                session_id      TEXT PRIMARY KEY,
                status          TEXT NOT NULL,            -- running | done | stopped
                attempts        INTEGER NOT NULL DEFAULT 0,  -- 연속 실패 횟수(성공 시 0)
                total_attempts  INTEGER NOT NULL DEFAULT 0,  -- 누적 시도 횟수
                last_error      TEXT,
                last_attempt_at REAL,
                created_at      REAL NOT NULL,
                updated_at      REAL NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
            )
        """)
        _conn.execute("""
            CREATE TABLE IF NOT EXISTS feedback_attempts (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id  TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                backend     TEXT NOT NULL,                -- openrouter | google
                provider    TEXT,                         -- 응답한 상류 공급자(성공 시)
                ok          INTEGER NOT NULL,
                error       TEXT,
                latency_ms  INTEGER NOT NULL,
                started_at  REAL NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
            )
        """)
        _conn.execute("""
            CREATE TABLE IF NOT EXISTS expert_rewards (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                phone       TEXT NOT NULL,
                amount      INTEGER NOT NULL,
                memo        TEXT NOT NULL DEFAULT '',
                paid_at     REAL NOT NULL
            )
        """)
        for k, v in DEFAULT_SETTINGS.items():
            _conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v)
            )
        _conn.commit()


def _db() -> sqlite3.Connection:
    if _conn is None:
        raise RuntimeError("DB not initialized. Call init_db() first.")
    return _conn


# ---------------------------------------------------------------------------
# 백업
# ---------------------------------------------------------------------------

def backup(tag: str) -> Path:
    """온라인 백업. backups/study_<날짜시각>_<tag>.db 생성."""
    assert _db_path and _backup_dir
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest = _backup_dir / f"study_{stamp}_{tag}.db"
    with _lock:
        target = sqlite3.connect(str(dest))
        try:
            _db().backup(target)
        finally:
            target.close()
    return dest


def purge_backups() -> int:
    """전화번호 치환 시 개인정보가 담긴 기존 백업을 모두 삭제."""
    assert _backup_dir
    n = 0
    for f in _backup_dir.glob("study_*.db"):
        f.unlink()
        n += 1
    return n


# ---------------------------------------------------------------------------
# 설정
# ---------------------------------------------------------------------------

def get_settings() -> dict[str, str]:
    with _lock:
        rows = _db().execute("SELECT key, value FROM settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


def set_setting(key: str, value: str) -> None:
    with _lock:
        _db().execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        _db().commit()


# ---------------------------------------------------------------------------
# 참여자
# ---------------------------------------------------------------------------

def get_participant_by_phone(phone: str) -> Optional[dict]:
    with _lock:
        row = _db().execute(
            "SELECT * FROM participants WHERE phone = ?", (phone,)
        ).fetchone()
    return dict(row) if row else None


def get_participant(pid: str) -> Optional[dict]:
    with _lock:
        row = _db().execute(
            "SELECT * FROM participants WHERE id = ?", (pid,)
        ).fetchone()
    return dict(row) if row else None


def create_participant(phone: str, consent_answers: dict, lang: str) -> dict:
    pid = str(uuid.uuid4())
    now = time.time()
    with _lock:
        _db().execute(
            "INSERT INTO participants (id, phone, consent_answers, consented_at, lang, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (pid, phone, json.dumps(consent_answers, ensure_ascii=False), now, lang, now),
        )
        _db().commit()
    return get_participant(pid)  # type: ignore[return-value]


def set_background(pid: str, first_language: str, learn_period: str,
                   topik: str, native_korean: bool, ineligible: bool) -> None:
    with _lock:
        _db().execute(
            "UPDATE participants SET first_language = ?, learn_period = ?, topik = ?, "
            "native_korean = ?, background_at = ?, ineligible = ? WHERE id = ?",
            (first_language, learn_period, topik, int(native_korean), time.time(),
             int(ineligible), pid),
        )
        _db().commit()


def set_lang(pid: str, lang: str) -> None:
    with _lock:
        _db().execute("UPDATE participants SET lang = ? WHERE id = ?", (lang, pid))
        _db().commit()


def set_unlock_next(pid: str, val: bool) -> None:
    with _lock:
        _db().execute("UPDATE participants SET unlock_next = ? WHERE id = ?", (int(val), pid))
        _db().commit()


def delete_sessions_from(pid: str, session_no: int) -> int:
    """해당 회차부터 이후 쓰기 활동을 모두 삭제(메시지는 CASCADE).
    회차 번호가 꼬이지 않도록 이후 회차와 사후 설문도 함께 삭제한다."""
    with _lock:
        cur = _db().execute(
            "DELETE FROM sessions WHERE participant_id = ? AND session_no >= ?",
            (pid, session_no),
        )
        _db().execute(
            "DELETE FROM surveys WHERE participant_id = ? AND kind = 'post'", (pid,)
        )
        _db().commit()
    return cur.rowcount


def delete_participant(pid: str) -> bool:
    with _lock:
        cur = _db().execute("DELETE FROM participants WHERE id = ?", (pid,))
        _db().commit()
    return cur.rowcount > 0


def list_participants() -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT * FROM participants ORDER BY created_at ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def replace_phones() -> int:
    """전화번호를 참여 코드(P01, P02, ...)로 치환. 치환된 인원 수 반환."""
    with _lock:
        rows = _db().execute(
            "SELECT id FROM participants WHERE phone_replaced = 0 ORDER BY created_at ASC"
        ).fetchall()
        existing = _db().execute(
            "SELECT COUNT(*) AS n FROM participants WHERE phone_replaced = 1"
        ).fetchone()["n"]
        for i, r in enumerate(rows):
            code = f"P{existing + i + 1:02d}"
            _db().execute(
                "UPDATE participants SET phone = ?, phone_replaced = 1 WHERE id = ?",
                (code, r["id"]),
            )
        _db().execute("DELETE FROM tokens")
        _db().commit()
    return len(rows)


# ---------------------------------------------------------------------------
# 설문
# ---------------------------------------------------------------------------

def get_survey(pid: str, kind: str) -> Optional[dict]:
    with _lock:
        row = _db().execute(
            "SELECT * FROM surveys WHERE participant_id = ? AND kind = ?", (pid, kind)
        ).fetchone()
    return dict(row) if row else None


def save_survey(pid: str, kind: str, answers: dict) -> None:
    with _lock:
        _db().execute(
            "INSERT INTO surveys (participant_id, kind, answers, submitted_at) VALUES (?, ?, ?, ?)",
            (pid, kind, json.dumps(answers, ensure_ascii=False), time.time()),
        )
        _db().commit()


def list_surveys() -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT s.*, p.phone FROM surveys s JOIN participants p ON p.id = s.participant_id "
            "ORDER BY s.submitted_at ASC"
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# 쓰기 활동 (세션)
# ---------------------------------------------------------------------------

def list_sessions(pid: str) -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT * FROM sessions WHERE participant_id = ? ORDER BY session_no ASC",
            (pid,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_session(sid: str, pid: str) -> Optional[dict]:
    with _lock:
        row = _db().execute(
            "SELECT * FROM sessions WHERE id = ? AND participant_id = ?", (sid, pid)
        ).fetchone()
    return dict(row) if row else None


def create_session(pid: str, session_no: int, topic_id: str) -> dict:
    sid = str(uuid.uuid4())
    with _lock:
        _db().execute(
            "INSERT INTO sessions (id, participant_id, session_no, topic_id, stage, started_at) "
            "VALUES (?, ?, ?, ?, 'draft', ?)",
            (sid, pid, session_no, topic_id, time.time()),
        )
        _db().execute("UPDATE participants SET unlock_next = 0 WHERE id = ?", (pid,))
        _db().commit()
    return get_session(sid, pid)  # type: ignore[return-value]


def set_session_stage(sid: str, stage: str) -> None:
    now = time.time()
    with _lock:
        if stage == "done":
            _db().execute(
                "UPDATE sessions SET stage = ?, completed_at = ? WHERE id = ?", (stage, now, sid)
            )
        else:
            _db().execute("UPDATE sessions SET stage = ? WHERE id = ?", (stage, sid))
        _db().commit()


def set_session_chunks(sid: str, chunks: list[str]) -> None:
    """초고를 문장 단위로 나눈 결과를 저장하고 stage를 feedback으로 전환."""
    with _lock:
        _db().execute(
            "UPDATE sessions SET chunks = ?, next_chunk = 0, stage = 'feedback', draft_at = ? WHERE id = ?",
            (json.dumps(chunks, ensure_ascii=False), time.time(), sid),
        )
        _db().commit()


def get_session_by_id(sid: str) -> Optional[dict]:
    """참여자 검증 없이 세션 조회 (백그라운드 생성 작업용)."""
    with _lock:
        row = _db().execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()
    return dict(row) if row else None


def list_feedback_sessions() -> list[dict]:
    """피드백 생성이 끝나지 않은(stage = feedback) 세션 전부 (재시작 시 재개용)."""
    with _lock:
        rows = _db().execute(
            "SELECT s.* FROM sessions s JOIN participants p ON p.id = s.participant_id "
            "WHERE s.stage = 'feedback' AND p.withdrawn = 0 ORDER BY s.draft_at ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def commit_chunk_feedback(sid: str, chunk_index: int, user_message: str, learner_text: str,
                          rag_examples: str, feedback: str, provider: Optional[str]) -> bool:
    """문장 하나의 피드백을 원자적으로 기록: chunk·feedback 메시지 추가 + next_chunk 전진 +
    마지막 문장이면 stage를 chat으로. 세션의 next_chunk가 chunk_index와 다르면(이미 기록됨)
    아무것도 하지 않고 False를 돌려준다 — 같은 문장이 두 번 기록되거나 건너뛰는 일을 막는다."""
    now = time.time()
    with _lock:
        row = _db().execute(
            "SELECT next_chunk, chunks, stage FROM sessions WHERE id = ?", (sid,)
        ).fetchone()
        if not row or row["stage"] != "feedback" or row["next_chunk"] != chunk_index:
            return False
        total = len(json.loads(row["chunks"] or "[]"))
        _db().execute(
            "INSERT INTO messages (session_id, role, kind, learner_text, rag_examples, text, created_at, provider) "
            "VALUES (?, 'user', 'chunk', ?, ?, ?, ?, NULL)",
            (sid, learner_text, rag_examples or "", user_message, now),
        )
        _db().execute(
            "INSERT INTO messages (session_id, role, kind, learner_text, rag_examples, text, created_at, provider) "
            "VALUES (?, 'model', 'feedback', NULL, '', ?, ?, ?)",
            (sid, feedback, now, provider),
        )
        nxt = chunk_index + 1
        if nxt >= total:
            _db().execute("UPDATE sessions SET next_chunk = ?, stage = 'chat' WHERE id = ?", (nxt, sid))
        else:
            _db().execute("UPDATE sessions SET next_chunk = ? WHERE id = ?", (nxt, sid))
        _db().commit()
    return True


def get_feedback_job(sid: str) -> Optional[dict]:
    with _lock:
        row = _db().execute("SELECT * FROM feedback_jobs WHERE session_id = ?", (sid,)).fetchone()
    return dict(row) if row else None


def upsert_feedback_job(sid: str, status: str, *, attempts: Optional[int] = None,
                        total_attempts_add: int = 0, last_error: Optional[str] = "__keep__",
                        touch_attempt: bool = False) -> None:
    """작업 상태 갱신. last_error 기본값은 유지(변경 안 함), None을 넘기면 지운다."""
    now = time.time()
    with _lock:
        _db().execute(
            "INSERT INTO feedback_jobs (session_id, status, created_at, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(session_id) DO UPDATE SET status = excluded.status, updated_at = excluded.updated_at",
            (sid, status, now, now),
        )
        if attempts is not None:
            _db().execute("UPDATE feedback_jobs SET attempts = ? WHERE session_id = ?", (attempts, sid))
        if total_attempts_add:
            _db().execute("UPDATE feedback_jobs SET total_attempts = total_attempts + ? WHERE session_id = ?",
                          (total_attempts_add, sid))
        if last_error != "__keep__":
            _db().execute("UPDATE feedback_jobs SET last_error = ? WHERE session_id = ?", (last_error, sid))
        if touch_attempt:
            _db().execute("UPDATE feedback_jobs SET last_attempt_at = ? WHERE session_id = ?", (now, sid))
        _db().commit()


def add_feedback_attempt(sid: str, chunk_index: int, backend: str, provider: Optional[str],
                         ok: bool, error: Optional[str], latency_ms: int, started_at: float) -> None:
    with _lock:
        _db().execute(
            "INSERT INTO feedback_attempts (session_id, chunk_index, backend, provider, ok, error, latency_ms, started_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (sid, chunk_index, backend, provider, int(ok), (error or None) and error[:300], latency_ms, started_at),
        )
        _db().commit()


def list_feedback_attempts(sid: str) -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT * FROM feedback_attempts WHERE session_id = ? ORDER BY id ASC", (sid,)
        ).fetchall()
    return [dict(r) for r in rows]


def advance_chunk(sid: str) -> None:
    with _lock:
        _db().execute("UPDATE sessions SET next_chunk = next_chunk + 1 WHERE id = ?", (sid,))
        _db().commit()


def append_message(sid: str, role: str, kind: str, text: str,
                   learner_text: Optional[str] = None,
                   rag_examples: Optional[str] = None,
                   provider: Optional[str] = None) -> None:
    with _lock:
        _db().execute(
            "INSERT INTO messages (session_id, role, kind, learner_text, rag_examples, text, created_at, provider) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (sid, role, kind, learner_text, rag_examples or "", text, time.time(), provider),
        )
        _db().commit()


def get_messages(sid: str) -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY id ASC", (sid,)
        ).fetchall()
    return [dict(r) for r in rows]


def list_all_messages() -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT m.*, s.session_no, s.topic_id, s.participant_id, p.phone "
            "FROM messages m JOIN sessions s ON s.id = m.session_id "
            "JOIN participants p ON p.id = s.participant_id "
            "ORDER BY p.created_at ASC, s.session_no ASC, m.id ASC"
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# 전문가 검토 응답 (익명: 응답 내용과 제출 시각만 저장)
# ---------------------------------------------------------------------------

def save_expert_response(answers: dict) -> int:
    with _lock:
        cur = _db().execute(
            "INSERT INTO expert_responses (answers, submitted_at) VALUES (?, ?)",
            (json.dumps(answers, ensure_ascii=False), time.time()),
        )
        _db().commit()
    return cur.lastrowid


def list_expert_responses() -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT * FROM expert_responses ORDER BY submitted_at ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_expert_response(rid: int) -> bool:
    with _lock:
        cur = _db().execute("DELETE FROM expert_responses WHERE id = ?", (rid,))
        _db().commit()
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# 토큰 (참여자 로그인 세션, 서버 재시작에도 유지)
# ---------------------------------------------------------------------------

def create_token(token: str, pid: str) -> None:
    with _lock:
        _db().execute(
            "INSERT INTO tokens (token, participant_id, created_at) VALUES (?, ?, ?)",
            (token, pid, time.time()),
        )
        _db().commit()


def get_token_participant(token: str) -> Optional[str]:
    with _lock:
        row = _db().execute(
            "SELECT participant_id FROM tokens WHERE token = ?", (token,)
        ).fetchone()
    return row["participant_id"] if row else None


def delete_token(token: str) -> None:
    with _lock:
        _db().execute("DELETE FROM tokens WHERE token = ?", (token,))
        _db().commit()


# ---------------------------------------------------------------------------
# 지출 내역 (연구 경비 장부)
# ---------------------------------------------------------------------------

def add_expense(category: str, amount: int, memo: str, spent_at: float) -> int:
    with _lock:
        cur = _db().execute(
            "INSERT INTO expenses (category, amount, memo, spent_at) VALUES (?, ?, ?, ?)",
            (category, amount, memo, spent_at),
        )
        _db().commit()
    return cur.lastrowid


def list_expenses() -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT * FROM expenses ORDER BY spent_at DESC, id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_expense(eid: int) -> bool:
    with _lock:
        cur = _db().execute("DELETE FROM expenses WHERE id = ?", (eid,))
        _db().commit()
    return cur.rowcount > 0


def set_reward(pid: str, ts: Optional[float]) -> None:
    with _lock:
        _db().execute("UPDATE participants SET reward_paid_at = ? WHERE id = ?", (ts, pid))
        _db().commit()


# ---------------------------------------------------------------------------
# 전문가 사례 지급 기록 (번호별 — 중복 지급/누락 방지)
# ---------------------------------------------------------------------------

def add_expert_reward(phone: str, amount: int, memo: str, paid_at: float) -> int:
    with _lock:
        cur = _db().execute(
            "INSERT INTO expert_rewards (phone, amount, memo, paid_at) VALUES (?, ?, ?, ?)",
            (phone, amount, memo, paid_at),
        )
        _db().commit()
    return cur.lastrowid


def list_expert_rewards() -> list[dict]:
    with _lock:
        rows = _db().execute(
            "SELECT * FROM expert_rewards ORDER BY paid_at DESC, id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_expert_reward(rid: int) -> bool:
    with _lock:
        cur = _db().execute("DELETE FROM expert_rewards WHERE id = ?", (rid,))
        _db().commit()
    return cur.rowcount > 0
