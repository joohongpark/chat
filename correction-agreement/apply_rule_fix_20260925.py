"""판정 규칙 통일 정정 — 2026-09-25.

1) 부분 인용 처리 규칙(부록 C 신설): 챗봇이 어절 일부만 인용해 제안한 경우, 제안을 원어절에
   적용한 결과 어절을 기준으로 판정한다. 표본 2237 '여해→여행'(원어절 '여해를')은 적용 결과
   '여행를'에 조사 오류가 남으므로 불완전 수정. (동형 표본 1561 '디자이→디자인'과 통일)
2) 판정 절차 1단계: 챗봇이 해당 자리를 지적하지 않았으면 미탐지. 자동 분류 '미탐지_후보'인데
   최종 '불완전 수정'으로 남아 있던 9건을 미탐지로 정정(표본 581은 감사 때 챗봇 단독 행을
   통합한 정당한 기록이므로 제외). 문맥 의존 여부(flag)는 연구자가 대시보드에서 재확인.
규칙 결정 사례는 재판정 대상이 아니므로 재판정 표본에서 제외한다.
실행 전 백업: results_pre_rule_fix_20260925.db
"""
import sqlite3, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
DB = HERE / "results.db"
MODEL, PV, COND = "gemma-4-31b-it", "v1.4", "rag"
MARK = "규칙정정_20260925"
NOW = time.strftime("%Y-%m-%dT%H:%M:%S")

conn = sqlite3.connect(DB, timeout=30)
conn.row_factory = sqlite3.Row
W = "model=? AND prompt_version=? AND 조건=? AND 표본_번호=? AND 문장=? AND case_key=?"

def rows(sql, params):
    return conn.execute(sql, params).fetchall()

# 1) 여해를
t1 = rows("SELECT 표본_번호, 문장, case_key, final_category, final_subtype, in_recheck_sample FROM cases_view "
          "WHERE model=? AND prompt_version=? AND 조건=? AND 표본_번호=2237 AND 문장 LIKE '%여해를%' "
          "AND 원어절='여해를'", (MODEL, PV, COND))
assert len(t1) == 1 and t1[0]["final_subtype"] == "표현 선택 차이", [dict(r) for r in t1]

# 2) 미탐지 후보인데 불완전 수정 (581 제외)
t2 = rows("SELECT 표본_번호, 문장, case_key, final_category, final_subtype, in_recheck_sample FROM cases_view "
          "WHERE model=? AND prompt_version=? AND 조건=? AND auto_candidate='미탐지_후보' "
          "AND final_subtype='불완전 수정' AND 표본_번호 != 581", (MODEL, PV, COND))
assert len(t2) == 9, len(t2)

with conn:
    r = t1[0]; ident = (MODEL, PV, COND, r["표본_번호"], r["문장"], r["case_key"])
    conn.execute(f"UPDATE judgments SET final_subtype='불완전 수정', "
                 f"note=IFNULL(note,'') || ?, judged_at=? WHERE {W}",
                 (f"; {MARK}(부분 인용 규칙: 적용 결과 '여행를' 조사 오류 잔존; 이전: 표현 선택 차이)", NOW, *ident))
    removed = 0
    if r["in_recheck_sample"]:
        conn.execute(f"UPDATE judgments SET in_recheck_sample=0, recheck_category=NULL, recheck_subtype=NULL, "
                     f"recheck_path=NULL, recheck_note=NULL, recheck_at=NULL WHERE {W}", ident); removed += 1
    for r in t2:
        ident = (MODEL, PV, COND, r["표본_번호"], r["문장"], r["case_key"])
        conn.execute(f"UPDATE judgments SET final_category='불일치', final_subtype='미탐지', "
                     f"note=IFNULL(note,'') || ?, judged_at=? WHERE {W}",
                     (f"; {MARK}(챗봇 미지적 자리 → 미탐지; 문맥 의존 여부 재확인 필요; 이전: 부분 일치/불완전 수정)", NOW, *ident))
        if r["in_recheck_sample"]:
            conn.execute(f"UPDATE judgments SET in_recheck_sample=0, recheck_category=NULL, recheck_subtype=NULL, "
                         f"recheck_path=NULL, recheck_note=NULL, recheck_at=NULL WHERE {W}", ident); removed += 1
print(f"정정: 여해 1건 + 미탐지 9건 = 10건, 재판정 표본 제외 {removed}건")
rt = conn.execute("SELECT COUNT(*) FROM judgments WHERE model=? AND prompt_version=? AND 조건=? AND in_recheck_sample=1",
                  (MODEL, PV, COND)).fetchone()[0]
print("재판정 표본:", rt, "건")
print("정정 대상 표본:", [r["표본_번호"] for r in t2])
conn.close()
