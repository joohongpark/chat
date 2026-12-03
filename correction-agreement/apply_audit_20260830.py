"""챗봇 단독 편집 정합성 감사(2026-08-30) 결과를 판정 DB에 반영한다.

입력: 공유용/챗봇단독편집_정합성감사_20260830.csv (사용자 확인 반영본)
사전 조건: results_pre_audit_reflect_20260830.db 백업 존재

조치 종류
- 재분류(113건): o행 판정의 범주/하위범주를 감사 권장값으로 갱신
- 통합(8건): 같은 사건이 참조 행과 나뉘어 저장된 경우. 참조 행 판정을 확정값으로
  갱신하고 o행은 edit_cases와 judgments에서 제거 (2.11~2.12 선례와 동일)
- 무효 행 제거(3건): 무변경/무효 제안 행을 edit_cases와 judgments에서 제거
- 표본 6915 참조 행 1건: 같은 문장의 다른 참조 행과 동일하게
  분석 제외(원문 판독·의도 불확실)로 재판정 (사용자 확인 2026-08-30)
"""
import csv
import os
import sqlite3
import sys

# 감사 결과 표. 말뭉치 문장이 들어 있어 저장소에는 포함하지 않는다.
CSV_PATH = os.environ.get("AUDIT_CSV", "챗봇단독편집_정합성감사_20260830.csv")
DB_PATH = "results.db"
MODEL, PV, COND = "gemma-4-31b-it", "v1.4", "rag"
MARK = "감사 반영 2026-08-30"

# 통합 대상: 표본 번호 -> (참조 case_key, 확정 범주, 확정 하위범주, flag)
MERGES = {
    581: ("w:2", "부분 일치", "불완전 수정", ""),
    1466: ("w:6", "완전 일치", None, ""),
    1959: ("w:2", "부분 일치", "표현 선택 차이", "대체_위치_수정"),
    2204: ("w:1", "완전 일치", None, ""),
    2339: ("w:1", "완전 일치", None, ""),
    13528: ("w:3", "완전 일치", None, ""),
    28155: ("w:5", "완전 일치", None, ""),
    28321: ("w:3", "완전 일치", None, ""),
}

con = sqlite3.connect(DB_PATH)
cur = con.cursor()


def jwhere(sample, sent, ck):
    return ("model=? AND prompt_version=? AND 조건=? AND 표본_번호=? AND 문장=? AND case_key=?",
            [MODEL, PV, COND, sample, sent, ck])


def append_note(sample, sent, ck, extra):
    w, p = jwhere(sample, sent, ck)
    old = cur.execute(f"SELECT COALESCE(note,'') FROM judgments WHERE {w}", p).fetchone()
    if old is None:
        raise SystemExit(f"판정 없음: {sample} {ck}")
    return (old[0] + "; " + extra) if old[0].strip() else extra


def update_judgment(sample, sent, ck, cat, sub, flag, clear_path=True):
    note = append_note(sample, sent, ck, MARK)
    w, p = jwhere(sample, sent, ck)
    sets = "final_category=?, final_subtype=?, flag=?, note=?"
    vals = [cat, sub, flag, note]
    if clear_path:
        sets += ", decision_path=''"
    cur.execute(f"UPDATE judgments SET {sets} WHERE {w}", vals + p)
    assert cur.rowcount == 1, f"갱신 실패: {sample} {ck}"


def delete_case(sample, sent, ck):
    row = cur.execute(
        "SELECT id FROM cases_view WHERE model=? AND prompt_version=? AND 조건=? "
        "AND 표본_번호=? AND 문장=? AND case_key=?",
        [MODEL, PV, COND, sample, sent, ck]).fetchone()
    assert row, f"edit_cases에 없음: {sample} {ck}"
    cur.execute("DELETE FROM edit_cases WHERE id=?", (row[0],))
    w, p = jwhere(sample, sent, ck)
    cur.execute(f"DELETE FROM judgments WHERE {w}", p)


with open(CSV_PATH, encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))

n_reclass = n_merge = n_remove = 0
for r in rows:
    sample, sent, ck = int(r["표본번호"]), r["문장"], r["case_key"]
    action = r["권장조치"]
    if action == "재분류":
        sub = r["권장하위범주"] or None
        update_judgment(sample, sent, ck, r["권장범주"], sub, "")
        n_reclass += 1
    elif "통합" in action:
        wkey, cat, sub, flag = MERGES[sample]
        note = append_note(sample, sent, wkey, f"챗봇 단독 행({ck}) 통합, {MARK}")
        w, p = jwhere(sample, sent, wkey)
        old = cur.execute(f"SELECT final_category FROM judgments WHERE {w}", p).fetchone()
        clear = ", decision_path=''" if old[0] != cat else ""
        cur.execute(f"UPDATE judgments SET final_category=?, final_subtype=?, flag=?, note=?{clear} WHERE {w}",
                    [cat, sub, flag, note] + p)
        assert cur.rowcount == 1, f"통합 갱신 실패: {sample} {wkey}"
        delete_case(sample, sent, ck)
        n_merge += 1
    elif "제거" in action:
        delete_case(sample, sent, ck)
        n_remove += 1
    else:
        raise SystemExit(f"알 수 없는 조치: {action!r} (표본 {sample})")

# 표본 6915 참조 행: 같은 문장의 w:2와 동일 사유로 분석 제외
update_judgment(6915, "나는 어기에 기가 좋다.", "w:3",
                "분석 제외", "원문 판독·의도 불확실", "")
cur.execute("UPDATE judgments SET note=? WHERE model=? AND prompt_version=? AND 조건=? "
            "AND 표본_번호=6915 AND case_key='w:3'",
            ["원문이 이상함(문장 단위 일관 처리); " + MARK, MODEL, PV, COND])

con.commit()
print(f"재분류 {n_reclass}건, 통합 {n_merge}건, 무효 행 제거 {n_remove}건, 표본 6915 재판정 1건")

ok = cur.execute("PRAGMA integrity_check").fetchone()[0]
print("integrity_check:", ok)
if ok != "ok":
    sys.exit(1)

BASE = ("model=? AND prompt_version=? AND 조건=? AND ds_layer=0 "
        "AND final_category IS NOT NULL")
print("\n[참조 행] 범주 합계")
for cat, sub, n in cur.execute(
        f"SELECT final_category, COALESCE(final_subtype,''), COUNT(*) FROM cases_view "
        f"WHERE {BASE} AND 어절_번호 IS NOT NULL GROUP BY 1,2 ORDER BY 3 DESC",
        [MODEL, PV, COND]):
    print(f"  {cat} / {sub}: {n}")
print("\n[챗봇 단독 행] 범주 합계")
for cat, sub, n in cur.execute(
        f"SELECT final_category, COALESCE(final_subtype,''), COUNT(*) FROM cases_view "
        f"WHERE {BASE} AND 어절_번호 IS NULL GROUP BY 1,2 ORDER BY 3 DESC",
        [MODEL, PV, COND]):
    print(f"  {cat} / {sub}: {n}")
con.close()
