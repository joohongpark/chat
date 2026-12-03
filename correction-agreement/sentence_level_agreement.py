"""문장 단위 교정 일치율(보조 지표, 2026-09-26 신설).

선행 기준선(안현수 2024, 남신혜 2024)은 교정문 문자열의 문장 단위 일치율을 보고하므로
참조 편집 단위 주 지표(final_agreement_analysis.py)와 단위를 맞춘 보조 지표를 산출한다.

정의(gemma-4-31b-it, v1.4, rag, ds_layer=0):
- 분모: 유효 참조 편집(분석 제외가 아닌 참조 행)이 1건 이상 있고 미판정 사례가 없는 문장
- 문장 단위 완전 일치(참조 기준): 그 문장의 유효 참조 편집이 모두 완전 일치
- 문장 단위 완전 일치(엄격): 위 조건 + 유효 챗봇 단독 편집(부분 일치/불일치 행)이 없음
  → 챗봇 제안을 모두 적용한 문장이 참조 교정문과 같아지는 경우에 해당
- 문장 단위 포괄 일치: 유효 참조 편집이 모두 완전 일치 또는 부분 일치
- 포괄 일치(엄격): 위 조건 + 부적절 수정으로 판정된 챗봇 단독 편집이 없음
읽기 전용이며 DB를 수정하지 않는다.
"""
import collections
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL, PROMPT, CONDITION = "gemma-4-31b-it", "v1.4", "rag"


def main() -> None:
    conn = sqlite3.connect(f"file:{HERE / 'results.db'}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT 표본_번호, 문장, 어절_번호, final_category, final_subtype FROM cases_view "
        "WHERE model=? AND prompt_version=? AND 조건=? AND ds_layer=0",
        (MODEL, PROMPT, CONDITION)).fetchall()
    successful = conn.execute(
        "SELECT COUNT(*) FROM calls WHERE model=? AND prompt_version=? AND 조건=? AND status='success'",
        (MODEL, PROMPT, CONDITION)).fetchone()[0]

    sents = collections.defaultdict(lambda: {"ref": [], "solo": [], "pending": 0})
    for r in rows:
        s = sents[(r["표본_번호"], r["문장"])]
        if r["final_category"] is None:
            s["pending"] += 1
        elif r["어절_번호"] is not None:
            if r["final_category"] != "분석 제외":
                s["ref"].append(r["final_category"])
        elif r["final_category"] in ("부분 일치", "불일치"):
            s["solo"].append(r["final_subtype"])

    pending = [k for k, v in sents.items() if v["pending"]]
    valid = [v for v in sents.values() if v["ref"] and not v["pending"]]
    n = len(valid)

    def pct(k: int) -> str:
        return f"{k}\t{k / n * 100:.2f}%"

    exact = sum(all(c == "완전 일치" for c in v["ref"]) for v in valid)
    exact_strict = sum(all(c == "완전 일치" for c in v["ref"]) and not v["solo"] for v in valid)
    accepted = sum(all(c in ("완전 일치", "부분 일치") for c in v["ref"]) for v in valid)
    accepted_strict = sum(
        all(c in ("완전 일치", "부분 일치") for c in v["ref"]) and "부적절 수정" not in v["solo"]
        for v in valid)

    print("# 문장 단위 교정 일치율(보조 지표)")
    print(f"successful_sentences\t{successful}")
    print(f"sentences_with_valid_reference\t{n}")
    print(f"sentences_pending_judgment\t{len(pending)}\t{pending}")
    print(f"sentence_exact_reference_only\t{pct(exact)}")
    print(f"sentence_exact_strict_no_solo\t{pct(exact_strict)}")
    print(f"sentence_accepted_reference_only\t{pct(accepted)}")
    print(f"sentence_accepted_strict_no_inappropriate_solo\t{pct(accepted_strict)}")
    print("reference_edits_per_sentence\t" + repr(dict(collections.Counter(len(v["ref"]) for v in valid))))


if __name__ == "__main__":
    main()
