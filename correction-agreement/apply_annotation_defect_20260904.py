"""주석 결함(교정 결과가 원어절과 동일하거나 결합 불가) 자리의 판정 일괄 정정 — 2026-09-04.

부록 C.3(3): 무엇을 교정해야 하는지 확정할 수 없는 주석 결함 자리는 판정에서 제외하고
건수를 보고한다. 1차 판정에서 이 규칙이 일관되게 적용되지 않아(완전 일치 4, 미탐지 6,
표현 선택 차이 1) 전부 '분석 제외/참조 주석 결함'으로 통일한다.

같은 자리를 챗봇이 수정해 분리된 과잉수정 후보 짝도 같은 사유로 정정한다:
  - 1549 '좋아잘다→좋아요': 표현 선택 차이 → 분석 제외/참조 주석 결함
  - 5143 '놀하도→놀기도', 5799 '없찮다→없어요': 세부 유형을 '말뭉치 미주석 오류'에서
    '참조 주석 결함'으로 정정(주석이 없는 것이 아니라 결함 있는 주석이므로)

정정으로 판정이 규칙 결정 사례가 되므로, 재판정 표본에 들어 있던 해당 사례는
표본에서 제외한다(재판정 칸을 채우지 않는다 — 판정자 내 신뢰도 오염 방지).

실행 전 백업: results_pre_annotation_defect_20260904.db
"""
import sqlite3
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE / "results.db"
MODEL, PV, COND = "gemma-4-31b-it", "v1.4", "rag"
MARK = "주석결함정정_20260904"

conn = sqlite3.connect(DB, timeout=30)
conn.row_factory = sqlite3.Row

# ── 대상 식별 ──────────────────────────────────────────────────────────────
# 1) 참조 자리: auto_reason '주석 이상' 전체 (이미 '분석 제외/참조 주석 결함'인 3건 포함해도 무해)
refs = conn.execute(
    "SELECT 표본_번호, 문장, case_key, final_category, final_subtype, in_recheck_sample "
    "FROM cases_view WHERE model=? AND prompt_version=? AND 조건=? "
    "AND auto_reason LIKE '%주석 이상%'", (MODEL, PV, COND)).fetchall()

# 2) 챗봇 단독 짝 (명시 목록)
pairs = [
    (1549, "좋아잘다", "좋아요"),
    (5143, "놀하도", "놀기도"),
    (5799, "없찮다", "없어요"),
]
pair_rows = []
for sample, src, dst in pairs:
    r = conn.execute(
        "SELECT 표본_번호, 문장, case_key, final_category, final_subtype, in_recheck_sample "
        "FROM cases_view WHERE model=? AND prompt_version=? AND 조건=? AND 표본_번호=? "
        "AND auto_candidate='과잉수정_후보' AND 챗봇_고칠곳=? AND 챗봇_이렇게써요=?",
        (MODEL, PV, COND, sample, src, dst)).fetchall()
    assert len(r) == 1, (sample, src, dst, len(r))
    pair_rows.append(r[0])

targets = list(refs) + pair_rows
print(f"대상: 참조 자리 {len(refs)}건 + 짝 {len(pair_rows)}건 = {len(targets)}건")

changed = sample_removed = 0
with conn:
    for r in targets:
        ident = (MODEL, PV, COND, r["표본_번호"], r["문장"], r["case_key"])
        if not (r["final_category"] == "분석 제외" and r["final_subtype"] == "참조 주석 결함"):
            conn.execute(
                "UPDATE judgments SET final_category='분석 제외', final_subtype='참조 주석 결함', "
                "flag=NULL, note=IFNULL(note,'') || ?, judged_at=? "
                "WHERE model=? AND prompt_version=? AND 조건=? AND 표본_번호=? AND 문장=? AND case_key=?",
                (f"; {MARK}(이전: {r['final_category']}/{r['final_subtype']})",
                 time.strftime("%Y-%m-%dT%H:%M:%S"), *ident))
            changed += 1
        if r["in_recheck_sample"]:
            conn.execute(
                "UPDATE judgments SET in_recheck_sample=0, recheck_category=NULL, "
                "recheck_subtype=NULL, recheck_path=NULL, recheck_note=NULL, recheck_at=NULL "
                "WHERE model=? AND prompt_version=? AND 조건=? AND 표본_번호=? AND 문장=? AND case_key=?",
                ident)
            sample_removed += 1

print(f"범주 정정 {changed}건, 재판정 표본 제외 {sample_removed}건")

after = conn.execute(
    "SELECT final_category, final_subtype, COUNT(*) n FROM cases_view "
    "WHERE model=? AND prompt_version=? AND 조건=? AND auto_reason LIKE '%주석 이상%' "
    "GROUP BY 1,2", (MODEL, PV, COND)).fetchall()
print("정정 후 '주석 이상' 자리 분포:", [(x["final_category"], x["final_subtype"], x["n"]) for x in after])
rt = conn.execute(
    "SELECT COUNT(*) c FROM judgments WHERE model=? AND prompt_version=? AND 조건=? AND in_recheck_sample=1",
    (MODEL, PV, COND)).fetchone()["c"]
print("재판정 표본:", rt, "건")
conn.close()
