"""results.db 스키마 및 접근 헬퍼.

WAL 모드로 열어서, 배치 스크립트(쓰기 전담)와 대시보드(읽기 전담)가
서로 락 충돌 없이 동시에 접근할 수 있게 한다.
"""
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "results.db"
INPUT_SAMPLE_PATH = HERE / "input_sample.parquet"

CONDITIONS = ("rag", "standalone")  # rag: 유사 사례 검색 포함 / standalone: 언어모델 단독
DEFAULT_MODEL = "gemini-2.5-flash"
DEFAULT_PROMPT_VERSION = "v1.4"

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    표본_번호 INTEGER NOT NULL,
    문장 TEXT NOT NULL,
    한국어_등급 TEXT,
    오류어절수 INTEGER,
    조건 TEXT NOT NULL CHECK (조건 IN ('rag', 'standalone')),
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL DEFAULT 'v1.4',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'success', 'failed')),
    temperature REAL,
    raw_response TEXT,
    rag_examples TEXT,
    prompt_tokens INTEGER,
    candidates_tokens INTEGER,
    thinking_tokens INTEGER,
    error_message TEXT,
    requested_at TEXT,
    responded_at TEXT,
    UNIQUE(표본_번호, 문장, 조건, model, prompt_version)
);
CREATE INDEX IF NOT EXISTS idx_calls_status ON calls(status);
CREATE INDEX IF NOT EXISTS idx_calls_조건 ON calls(조건);
CREATE INDEX IF NOT EXISTS idx_calls_model ON calls(model);
CREATE INDEX IF NOT EXISTS idx_calls_prompt_version ON calls(prompt_version);
"""


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_connection()
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()


def seed_from_input(model: str = DEFAULT_MODEL, prompt_version: str = DEFAULT_PROMPT_VERSION,
                     sentences: "list[tuple] | None" = None,
                     conditions: "tuple[str, ...]" = CONDITIONS) -> int:
    """문장 x 조건 x model x prompt_version 조합을 pending 행으로 채운다.

    sentences를 안 주면 input_sample.parquet 전체(3,186문장)를 대상으로 하고,
    줄 경우 [(표본_번호, 문장, 한국어_등급, 오류어절수), ...] 형태의 부분집합만 시드한다
    (모델/프롬프트 비교용 파일럿 등). conditions로 rag/standalone 중 일부만 시드할 수도 있다
    (예: 범용 조건은 RAG 호출이 없으므로 standalone만 시드).
    이미 있는 조합은 INSERT OR IGNORE로 건너뛴다(재실행해도 안전, resumable).
    """
    if sentences is None:
        import pandas as pd

        df = pd.read_parquet(INPUT_SAMPLE_PATH)
        sentences = [
            (int(r["표본 번호"]), r["문장"], r["한국어 등급"], int(r["오류어절수"]))
            for _, r in df.iterrows()
        ]

    conn = get_connection()
    inserted = 0
    with conn:
        for sample_id, sentence, grade, err_n in sentences:
            for condition in conditions:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO calls
                        (표본_번호, 문장, 한국어_등급, 오류어절수, 조건, model, prompt_version, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
                    """,
                    (sample_id, sentence, grade, err_n, condition, model, prompt_version),
                )
                inserted += cur.rowcount
    conn.close()
    return inserted


def get_pending(limit: int | None = None, model: str | None = None, prompt_version: str | None = None,
                 condition: str | None = None, 표본_번호: "list[int] | None" = None):
    conn = get_connection()
    q = "SELECT * FROM calls WHERE status = 'pending'"
    params = []
    if model:
        q += " AND model = ?"
        params.append(model)
    if prompt_version:
        q += " AND prompt_version = ?"
        params.append(prompt_version)
    if condition:
        q += " AND 조건 = ?"
        params.append(condition)
    if 표본_번호:
        q += f" AND 표본_번호 IN ({','.join('?' * len(표본_번호))})"
        params.extend(표본_번호)
    q += " ORDER BY id"
    if limit:
        q += f" LIMIT {int(limit)}"
    rows = conn.execute(q, params).fetchall()
    conn.close()
    return rows


def mark_success(call_id: int, *, temperature, raw_response, rag_examples,
                  prompt_tokens, candidates_tokens, thinking_tokens, responded_at) -> None:
    conn = get_connection()
    with conn:
        conn.execute(
            """
            UPDATE calls SET status='success', temperature=?, raw_response=?, rag_examples=?,
                prompt_tokens=?, candidates_tokens=?, thinking_tokens=?, responded_at=?
            WHERE id=?
            """,
            (temperature, raw_response, rag_examples, prompt_tokens, candidates_tokens,
             thinking_tokens, responded_at, call_id),
        )
    conn.close()


def mark_failed(call_id: int, *, error_message, responded_at) -> None:
    conn = get_connection()
    with conn:
        conn.execute(
            "UPDATE calls SET status='failed', error_message=?, responded_at=? WHERE id=?",
            (error_message, responded_at, call_id),
        )
    conn.close()


def mark_requested(call_id: int, *, requested_at) -> None:
    conn = get_connection()
    with conn:
        conn.execute("UPDATE calls SET requested_at=? WHERE id=?", (requested_at, call_id))
    conn.close()


if __name__ == "__main__":
    init_db()
    n = seed_from_input()
    conn = get_connection()
    total = conn.execute("SELECT COUNT(*) c FROM calls").fetchone()["c"]
    by_cond = conn.execute("SELECT 조건, COUNT(*) c FROM calls GROUP BY 조건").fetchall()
    conn.close()
    print(f"새로 추가된 행: {n:,}")
    print(f"전체 행: {total:,}")
    for r in by_cond:
        print(f"  {r['조건']}: {r['c']:,}")
