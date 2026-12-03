"""수정된 자동 대조 규칙으로 edit_cases를 다시 만든다(조건 A, B 모두).

기존 행은 수정 전 파서로 생성된 것이므로 삭제 후 재생성한다. 이미 내린 판정은
안정적인 case_key를 쓰는 judgments 테이블에 별도로 저장되어 유지된다.

논문 332번째 문단의 1단계(자동 대조)에 해당하며, 최종 범주 확정은 연구자가 UI에서 수행한다.
"""
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import judgment_db  # noqa: E402

MODEL = "gemma-4-31b-it"
PROMPT = "v1.4"
CONDITIONS = ("rag", "standalone")


def main() -> None:
    t0 = time.time()
    judgment_db.init_db()

    if "--keep" not in sys.argv:
        conn = sqlite3.connect(HERE / "results.db")
        with conn:
            n = conn.execute(
                "DELETE FROM edit_cases WHERE model=? AND prompt_version=?", (MODEL, PROMPT)
            ).rowcount
        print(f"기존 행 삭제: {n:,}건", flush=True)
        conn.close()
    else:
        print("기존 행 유지(--keep) — 없는 조합만 추가한다", flush=True)

    for condition in CONDITIONS:
        stat = judgment_db.build_cases_for(MODEL, PROMPT, condition=condition)
        detail = ", ".join(f"{k} {v:,}" for k, v in stat.items())
        print(f"  조건 {condition:11} {detail}  ({time.time() - t0:.0f}초)", flush=True)

    conn = sqlite3.connect(HERE / "results.db")
    conn.row_factory = sqlite3.Row
    print("\n=== 조건별 자동 후보 분포 ===")
    for condition in CONDITIONS:
        rows = conn.execute(
            "SELECT auto_candidate, COUNT(*) c FROM edit_cases "
            "WHERE model=? AND prompt_version=? AND 조건=? GROUP BY 1 ORDER BY 2 DESC",
            (MODEL, PROMPT, condition)).fetchall()
        total = sum(r["c"] for r in rows)
        print(f"\n조건 {condition} — 총 {total:,}건")
        for r in rows:
            print(f"  {r['auto_candidate']:14} {r['c']:6,}  ({r['c'] / total * 100:5.1f}%)")
    conn.close()
    print(f"\n총 소요 {time.time() - t0:.0f}초")


if __name__ == "__main__":
    main()
