"""파서 수정 전후의 자동 후보 분포를 비교한다(검증용, DB를 변경하지 않는다)."""
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edit_events as E  # noqa: E402

MODEL = "gemma-4-31b-it"

t0 = time.time()
db = sqlite3.connect(Path(__file__).resolve().parent / "results.db")
db.row_factory = sqlite3.Row
rows = db.execute(
    "SELECT 표본_번호, 문장, raw_response FROM calls "
    "WHERE 조건='rag' AND model=? AND status='success'", (MODEL,)).fetchall()

E._build_reference_index()
E.unlabeled_corrections(1, "x")
print(f"인덱스 준비 {time.time() - t0:.0f}초", flush=True)

new = Counter()
total = 0
for r in rows:
    for c in E.build_edit_cases(r["표본_번호"], r["문장"], r["raw_response"]):
        new[c["auto_candidate"]] += 1
        total += 1

old = Counter()
for r in db.execute("SELECT auto_candidate, COUNT(*) n FROM edit_cases "
                    "WHERE model=? AND 조건='rag' GROUP BY 1", (MODEL,)):
    old[r["auto_candidate"]] = r["n"]

print("\n=== 자동 후보 분포: 수정 전 vs 수정 후 ===")
print(f"{'후보':14}{'전':>8}{'후':>8}{'차이':>9}")
for k in [E.CAND_EXACT, E.CAND_PARTIAL, E.CAND_MISS, E.CAND_OVER, E.CAND_REVIEW]:
    print(f"{k:14}{old[k]:8,}{new[k]:8,}{new[k] - old[k]:+9,}")
print(f"{'합계':14}{sum(old.values()):8,}{total:8,}")

ref_old = sum(old.values()) - old[E.CAND_OVER]
ref_new = total - new[E.CAND_OVER]
print(f"\n참조 편집 수 : 전 {ref_old:,} / 후 {ref_new:,}")
print(f"완전일치율   : {old[E.CAND_EXACT] / ref_old * 100:.1f}% -> {new[E.CAND_EXACT] / ref_new * 100:.1f}%")
print(f"완전+부분    : {(old[E.CAND_EXACT] + old[E.CAND_PARTIAL]) / ref_old * 100:.1f}%"
      f" -> {(new[E.CAND_EXACT] + new[E.CAND_PARTIAL]) / ref_new * 100:.1f}%")
print(f"\n총 소요 {time.time() - t0:.0f}초")
