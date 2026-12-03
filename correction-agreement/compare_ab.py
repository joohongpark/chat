"""조건 A(프롬프트+RAG)와 조건 B(동일 프롬프트, RAG 미적용)의 짝비교.

두 조건 모두 성공한 문장만 대상으로 하여 표본 구성 차이가 결과에 섞이지 않도록 한다
(논문 333번째 문단의 "동일한 검증용 오류문에 대해" 조건).

측정하는 것은 오류 '위치'를 찾았는지이며, 찾은 자리를 올바르게 고쳤는지는
표 3-7에 따른 연구자 판정의 몫이다.
"""
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import detection_metrics as DM  # noqa: E402

MODEL = "gemma-4-31b-it"
PROMPT = "v1.4"


def main() -> None:
    conn = sqlite3.connect(HERE / "results.db")
    conn.row_factory = sqlite3.Row

    paired = {
        (r["표본_번호"], r["문장"])
        for r in conn.execute(
            "SELECT 표본_번호, 문장 FROM calls "
            "WHERE model=? AND 조건='rag' AND prompt_version=? AND status='success' "
            "INTERSECT "
            "SELECT 표본_번호, 문장 FROM calls "
            "WHERE model=? AND 조건='standalone' AND prompt_version=? AND status='success'",
            (MODEL, PROMPT, MODEL, PROMPT))
    }
    print(f"=== 짝지어진 공통 문장 {len(paired):,}건 (분석 대상 3,186) ===\n")

    # 층 구성 — 완료분이 모집단을 대표하는지 점검
    all_rows = conn.execute(
        "SELECT 표본_번호, 문장, 한국어_등급, 오류어절수 FROM calls "
        "WHERE model=? AND 조건='rag' AND prompt_version=?", (MODEL, PROMPT)).fetchall()
    strata: dict = {}
    for r in all_rows:
        key = f"{r['한국어_등급']} / 오류 {r['오류어절수']}개"
        cell = strata.setdefault(key, [0, 0])
        cell[0] += 1
        if (r["표본_번호"], r["문장"]) in paired:
            cell[1] += 1
    print("층 구성 (대표성 점검)")
    for key in sorted(strata):
        total, done = strata[key]
        print(f"  {key:18} 모집단 {total:5,} ({total / len(all_rows) * 100:4.1f}%)"
              f"   짝 {done:5,} ({done / len(paired) * 100:4.1f}%)")

    results = {}
    print()
    for condition, label in [("rag", "A (프롬프트 + RAG)"),
                             ("standalone", "B (동일 프롬프트, RAG 미적용)")]:
        rows = [
            dict(r) for r in conn.execute(
                "SELECT 표본_번호, 문장, raw_response FROM calls "
                "WHERE model=? AND 조건=? AND prompt_version=? AND status='success'",
                (MODEL, condition, PROMPT))
            if (r["표본_번호"], r["문장"]) in paired
        ]
        m = DM.compute_detection_metrics(rows)
        results[condition] = m
        print(f"{label}")
        print(f"  Precision {m['precision']:.3f}   Recall {m['recall']:.3f}   F1 {m['f1']:.3f}")
        print(f"  TP {m['tp']:,} / FP {m['fp']:,} / FN {m['fn']:,}"
              f"   시스템 실패 {m['system_failures']} / 파싱 실패 {m['parse_failures']}")

    a, b = results["rag"], results["standalone"]
    print("\n=== 차이 (A - B) ===")
    print(f"  Precision {a['precision'] - b['precision']:+.3f}")
    print(f"  Recall    {a['recall'] - b['recall']:+.3f}")
    print(f"  F1        {a['f1'] - b['f1']:+.3f}")
    print(f"  TP {a['tp'] - b['tp']:+,}   FP {a['fp'] - b['fp']:+,}   FN {a['fn'] - b['fn']:+,}")
    conn.close()


if __name__ == "__main__":
    main()
