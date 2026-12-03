"""판정 결과를 edit_cases에서 별도 테이블(judgments)로 옮긴다.

edit_cases는 파서를 고칠 때마다 재생성하는 자동 대조 산물이라, 판정을 같은 테이블에
두면 재생성 때마다 함께 사라진다. 판정을 재생성해도 변하지 않는 case_key에 붙여
분리 보관한다.

옮긴 뒤 edit_cases에 남은 판정 열은 혼동을 막기 위해 삭제한다. 여러 번 실행해도
안전하다.
"""
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import judgment_db  # noqa: E402

STALE_COLUMNS = ["final_category", "final_subtype", "note", "judged_at",
                 "recheck_category", "recheck_subtype", "recheck_at", "in_recheck_sample"]


def main() -> None:
    judgment_db.init_db()
    conn = judgment_db.get_connection()

    cols = {r[1] for r in conn.execute("PRAGMA table_info(edit_cases)")}
    moved = 0
    if "final_category" in cols:
        rows = conn.execute(
            "SELECT model, prompt_version, 조건, 표본_번호, 문장, 어절_번호, "
            "챗봇_고칠곳, 챗봇_이렇게써요, final_category, final_subtype, note, judged_at, "
            "recheck_category, recheck_subtype, recheck_at, in_recheck_sample "
            "FROM edit_cases WHERE final_category IS NOT NULL OR recheck_category IS NOT NULL "
            "OR in_recheck_sample = 1"
        ).fetchall()
        with conn:
            for r in rows:
                key = judgment_db.case_key(r["어절_번호"], r["챗봇_고칠곳"], r["챗봇_이렇게써요"])
                conn.execute(
                    "INSERT OR REPLACE INTO judgments (model, prompt_version, 조건, 표본_번호, "
                    "문장, case_key, final_category, final_subtype, note, judged_at, "
                    "recheck_category, recheck_subtype, recheck_at, in_recheck_sample) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (r["model"], r["prompt_version"], r["조건"], r["표본_번호"], r["문장"], key,
                     r["final_category"], r["final_subtype"], r["note"], r["judged_at"],
                     r["recheck_category"], r["recheck_subtype"], r["recheck_at"],
                     r["in_recheck_sample"]))
                moved += 1
        print(f"판정 {moved}건을 judgments로 옮겼습니다.")
    else:
        print("edit_cases에 판정 열이 이미 없습니다(이전에 옮김).")

    # 뷰와 인덱스가 참조하고 있으면 열을 지울 수 없으므로 먼저 정리한다.
    conn.execute("DROP VIEW IF EXISTS cases_view")
    conn.execute("DROP INDEX IF EXISTS idx_ec_final")
    conn.execute("DROP INDEX IF EXISTS idx_ec_recheck")
    dropped = []
    for col in STALE_COLUMNS:
        if col in cols:
            conn.execute(f"ALTER TABLE edit_cases DROP COLUMN {col}")
            dropped.append(col)
    if dropped:
        print(f"edit_cases에서 삭제한 열: {', '.join(dropped)}")
    conn.executescript(judgment_db.VIEW_SCHEMA)
    conn.commit()

    total = conn.execute("SELECT COUNT(*) FROM judgments WHERE final_category IS NOT NULL").fetchone()[0]
    linked = conn.execute("SELECT COUNT(*) FROM cases_view WHERE final_category IS NOT NULL").fetchone()[0]
    print(f"judgments의 판정: {total}건 / 뷰에서 사례와 연결된 판정: {linked}건")
    if total != linked:
        print("  경고: 연결되지 않은 판정이 있습니다(사례가 사라졌거나 키가 달라짐).")
    conn.close()


if __name__ == "__main__":
    main()
