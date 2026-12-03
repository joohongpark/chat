"""2026-10-17 1차 판정 정정과 판정 규칙 적용을 results.db에 반영한다.

내용(연구자 확인 완료):
- 재판정 불일치 검토에서 확인된 1차 판정 기준 적용 오류 정정 262건과 이중 집계 통합 35건(B안)
- 판정 규칙 적용: 형태소 주석(Q1~Q4), 참조 교정 오류 한정, 외래어(Q5), 과잉 수정 원문 타당성 기준,
  과잉 수정 3단계 재검토, 참조 위치와 겹치는 과잉 수정 통합, '나→저' 교체 기준(반말 문장에서만 부적절)
입력: apply_rules_20261017.csv (표본_번호, 문장, case_key, proposed_category, proposed_subtype, proposed_flag)
백업: results_pre_rules_20261017.db
"""
import csv, sqlite3, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
DB = HERE / "results.db"
BAK = HERE / "results_pre_rules_20261017.db"
if BAK.exists():
    sys.exit("백업 파일이 이미 있습니다. 중복 실행을 막기 위해 중단합니다.")
src = sqlite3.connect(DB, timeout=30)
dst = sqlite3.connect(BAK); src.backup(dst); dst.close()
print("백업 완료:", BAK.name)
rows = list(csv.DictReader(open(HERE / "apply_rules_20261017.csv", encoding="utf-8")))
n = 0
with src:
    for r in rows:
        cur = src.execute(
            "UPDATE judgments SET final_category=?, final_subtype=?, flag=? "
            "WHERE model='gemma-4-31b-it' AND prompt_version='v1.4' AND 조건='rag' "
            "AND 표본_번호=? AND 문장=? AND case_key=?",
            (r["proposed_category"], r["proposed_subtype"] or None, r["proposed_flag"] or None,
             int(r["표본_번호"]), r["문장"], r["case_key"]))
        if cur.rowcount != 1:
            raise SystemExit(f"대상 행이 1개가 아님: {r['표본_번호']} {r['case_key']} ({cur.rowcount})")
        n += 1
src.close()
print("반영", n, "건")
