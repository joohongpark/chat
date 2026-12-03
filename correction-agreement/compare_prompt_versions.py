"""프롬프트 판본 사이의 과소 지적과 과잉 지적을 짝비교한다.

v1.6은 두 문제를 겨냥해 수정한 판본이다.
  - 과소 지적: 오류가 있는데 "고칠 곳이 없습니다"로 답하는 경우
  - 과잉 지적: 말뭉치 오류가 1개인데 수정 항목을 2개 제시하는 경우

두 판본이 모두 응답한 문장만 대상으로 하여 표본 구성 차이를 배제한다.
"""
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from edit_events import extract_chatbot_edits  # noqa: E402

MODEL = "gemma-4-31b-it"
BASE, NEW = "v1.4", "v1.6"


def collect(conn, prompt_version, keys):
    rows = [
        r for r in conn.execute(
            "SELECT 표본_번호, 문장, 오류어절수, raw_response FROM calls "
            "WHERE model=? AND 조건='rag' AND prompt_version=? AND status='success'",
            (MODEL, prompt_version))
        if (r["표본_번호"], r["문장"]) in keys
    ]
    stat = {"n": len(rows), "silent": 0, "over": 0, "items": 0, "parsed": 0,
            "fail": 0, "one_error": 0}
    for r in rows:
        edits = extract_chatbot_edits(r["raw_response"])
        if r["오류어절수"] == 1:
            stat["one_error"] += 1
        if edits == []:
            stat["silent"] += 1
        elif isinstance(edits, list):
            stat["parsed"] += 1
            stat["items"] += len(edits)
            if r["오류어절수"] == 1 and len(edits) >= 2:
                stat["over"] += 1
        else:
            stat["fail"] += 1
    return stat


def main() -> None:
    conn = sqlite3.connect(f"file:{HERE / 'results.db'}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row

    keys = {
        (r["표본_번호"], r["문장"])
        for r in conn.execute(
            "SELECT 표본_번호, 문장 FROM calls WHERE model=? AND 조건='rag' "
            "AND prompt_version=? AND status='success' "
            "INTERSECT "
            "SELECT 표본_번호, 문장 FROM calls WHERE model=? AND 조건='rag' "
            "AND prompt_version=? AND status='success'",
            (MODEL, BASE, MODEL, NEW))
    }
    print(f"=== 두 판본이 모두 응답한 {len(keys):,}문장 짝비교 ===\n")

    a, b = collect(conn, BASE, keys), collect(conn, NEW, keys)
    print(f"{'':24}{BASE:>10}{NEW:>10}{'차이':>11}")
    print(f"{'응답 수':24}{a['n']:10,}{b['n']:10,}")

    sa, sb = a["silent"] / a["n"] * 100, b["silent"] / b["n"] * 100
    print(f"{'고칠 곳 없음':24}{sa:9.1f}%{sb:9.1f}%{sb - sa:+10.1f}%p")

    if a["one_error"]:
        oa = a["over"] / a["one_error"] * 100
        ob = b["over"] / b["one_error"] * 100
        print(f"{'오류1개인데 2항목':24}{oa:9.1f}%{ob:9.1f}%{ob - oa:+10.1f}%p"
              f"   (오류1개 {a['one_error']:,}문장 기준)")

    if a["parsed"] and b["parsed"]:
        ia, ib = a["items"] / a["parsed"], b["items"] / b["parsed"]
        print(f"{'수정 항목 평균':24}{ia:10.2f}{ib:10.2f}{ib - ia:+10.2f}")

    fa, fb = a["fail"] / a["n"] * 100, b["fail"] / b["n"] * 100
    print(f"{'파싱 실패':24}{fa:9.1f}%{fb:9.1f}%{fb - fa:+10.1f}%p")
    conn.close()


if __name__ == "__main__":
    main()
