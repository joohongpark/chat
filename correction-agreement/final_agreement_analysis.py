"""논문 3.6.2의 최종 교정 일치도 지표를 재현한다.

주 지표의 단위는 DS를 제외한 유효한 참조 편집이다. 참조가 없는 챗봇 단독 편집은
주 지표에 섞지 않고 별도 양상과 100문장당 과잉 수정 건수로 보고한다. 이 스크립트는
DB를 읽기 전용으로 열며 어떤 판정도 변경하지 않는다.
"""
from __future__ import annotations

import os
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd


HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "results.db"
DATA_DIR = Path(os.environ.get("CHAT_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
CORPUS_PATH = DATA_DIR / "말뭉치_2024.parquet.gzip"
POPULATION_PATH = DATA_DIR / "population_written_errors.parquet"
VERIFICATION_PATH = DATA_DIR / "verification_pool.parquet"
MODEL = "gemma-4-31b-it"
PROMPT = "v1.4"
CONDITION = "rag"
BOOTSTRAP_SEED = 20260830
BOOTSTRAP_REPS = 20_000


def pct(numerator: int, denominator: int) -> float:
    return numerator / denominator * 100 if denominator else float("nan")


def cluster_bootstrap_ci(
    rows: pd.DataFrame,
    numerator_mask: pd.Series,
    *,
    reps: int = BOOTSTRAP_REPS,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float]:
    """표본 번호를 군집으로 삼은 백분위 부트스트랩 95% 신뢰구간."""
    work = pd.DataFrame(
        {
            "cluster": rows["표본_번호"].astype(int),
            "numerator": numerator_mask.astype(int),
            "denominator": 1,
        }
    )
    grouped = work.groupby("cluster", sort=True)[["numerator", "denominator"]].sum()
    values = grouped.to_numpy(dtype=np.int64)
    n_clusters = len(values)
    rng = np.random.default_rng(seed)
    estimates = np.empty(reps, dtype=float)
    for i in range(reps):
        picked = values[rng.integers(0, n_clusters, size=n_clusters)]
        estimates[i] = picked[:, 0].sum() / picked[:, 1].sum() * 100
    low, high = np.quantile(estimates, [0.025, 0.975])
    return float(low), float(high)


def error_type(codes: set[str]) -> str:
    labels = []
    if any(code.startswith("F") and code.endswith("P") for code in codes):
        labels.append("조사")
    if any(code.startswith("F") and code.endswith("E") for code in codes):
        labels.append("어미")
    if any(code.startswith("C") for code in codes):
        labels.append("어휘")
    return "+".join(labels) if labels else "기타"


def load_error_types() -> dict[tuple[int, str, int], str]:
    corpus = pd.read_parquet(
        CORPUS_PATH,
        columns=["표본 번호", "문장", "어절 번호", "오류 위치"],
    )
    code_map: dict[tuple[int, str, int], set[str]] = defaultdict(set)
    for sample_id, sentence, word_no, raw_codes in corpus.itertuples(index=False, name=None):
        for code in str(raw_codes).split(";"):
            if code and code not in {"0", "nan"}:
                code_map[(int(sample_id), str(sentence), int(word_no))].add(code)
    return {key: error_type(codes) for key, codes in code_map.items()}


def summarize_group(group: pd.DataFrame) -> dict[str, float | int]:
    n = len(group)
    exact = int((group["final_category"] == "완전 일치").sum())
    partial = int((group["final_category"] == "부분 일치").sum())
    missed = int((group["final_subtype"] == "미탐지").sum())
    inappropriate = int((group["final_subtype"] == "부적절 수정").sum())
    return {
        "n": n,
        "exact_n": exact,
        "exact_pct": pct(exact, n),
        "accepted_n": exact + partial,
        "accepted_pct": pct(exact + partial, n),
        "missed_n": missed,
        "missed_pct": pct(missed, n),
        "inappropriate_n": inappropriate,
        "inappropriate_pct": pct(inappropriate, n),
    }


def design_weighted_rates(reference: pd.DataFrame) -> tuple[float, float]:
    """최초 층화 추출 확률을 반영한 Hájek 비율 추정값."""
    strata = ["오류유형조합", "한국어 등급"]
    population = pd.read_parquet(POPULATION_PATH, columns=[*strata])
    verification = pd.read_parquet(
        VERIFICATION_PATH,
        columns=["표본 번호", "문장", *strata],
    ).rename(columns={"표본 번호": "표본_번호"})
    weights = (
        population.groupby(strata, dropna=False).size()
        / verification.groupby(strata, dropna=False).size()
    ).rename("weight").reset_index()
    sentence_strata = verification.drop_duplicates(["표본_번호", "문장"])
    work = reference.merge(
        sentence_strata,
        on=["표본_번호", "문장"],
        how="left",
        validate="many_to_one",
        suffixes=("", "_design"),
    ).merge(weights, on=strata, how="left", validate="many_to_one")
    if work["weight"].isna().any():
        raise RuntimeError("설계 가중치를 연결하지 못한 참조 편집이 있습니다.")
    exact = (work["final_category"] == "완전 일치").astype(int)
    accepted = work["final_category"].isin(["완전 일치", "부분 일치"]).astype(int)
    denominator = work["weight"].sum()
    return (
        float((work["weight"] * exact).sum() / denominator * 100),
        float((work["weight"] * accepted).sum() / denominator * 100),
    )


def print_group_table(title: str, rows: pd.DataFrame, column: str) -> None:
    print(f"\n## {title}")
    print("group\tn\texact_n\texact_pct\texact_partial_n\texact_partial_pct\tmissed_pct\tinappropriate_pct")
    for value, group in rows.groupby(column, dropna=False, sort=True):
        s = summarize_group(group)
        print(
            f"{value}\t{s['n']}\t{s['exact_n']}\t{s['exact_pct']:.2f}\t"
            f"{s['accepted_n']}\t{s['accepted_pct']:.2f}\t"
            f"{s['missed_pct']:.2f}\t{s['inappropriate_pct']:.2f}"
        )


def print_error_type_table(rows: pd.DataFrame) -> None:
    """조사, 어미, 어휘를 다중 응답 방식으로 보고한다.

    한 참조 편집에 둘 이상의 오류 위치가 붙을 수 있으므로 유형별 N의 합은 전체 N보다
    클 수 있다. 복합 유형을 매우 작은 별도 셀로 쪼개지 않기 위한 보고 방식이다.
    """
    print("\n## 오류 유형별")
    print("group\tn\texact_n\texact_pct\texact_partial_n\texact_partial_pct\tmissed_pct\tinappropriate_pct")
    masks = {
        "조사": rows["오류유형"].str.split("+").map(lambda x: "조사" in x),
        "어미": rows["오류유형"].str.split("+").map(lambda x: "어미" in x),
        "어휘": rows["오류유형"].str.split("+").map(lambda x: "어휘" in x),
        "기타": rows["오류유형"] == "기타",
    }
    for label, mask in masks.items():
        s = summarize_group(rows[mask])
        print(
            f"{label}\t{s['n']}\t{s['exact_n']}\t{s['exact_pct']:.2f}\t"
            f"{s['accepted_n']}\t{s['accepted_pct']:.2f}\t"
            f"{s['missed_pct']:.2f}\t{s['inappropriate_pct']:.2f}"
        )
    print("note\t다중 유형 324건이 중복 집계되어 유형별 N의 합은 전체 N과 다름")


def main() -> None:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    integrity = conn.execute("PRAGMA quick_check").fetchone()[0]
    if integrity != "ok":
        raise SystemExit(f"DB quick_check 실패: {integrity}")

    calls = pd.read_sql_query(
        """
        SELECT 표본_번호, 문장, 한국어_등급, 오류어절수, status
        FROM calls
        WHERE model=? AND prompt_version=? AND 조건=?
        """,
        conn,
        params=(MODEL, PROMPT, CONDITION),
    )
    cases = pd.read_sql_query(
        """
        SELECT 표본_번호, 문장, 어절_번호, case_key, final_category,
               final_subtype, flag, decision_path
        FROM cases_view
        WHERE model=? AND prompt_version=? AND 조건=? AND ds_layer=0
        """,
        conn,
        params=(MODEL, PROMPT, CONDITION),
    )
    conn.close()

    call_meta = calls.drop_duplicates(["표본_번호", "문장"])[
        ["표본_번호", "문장", "한국어_등급", "오류어절수"]
    ]
    cases = cases.merge(call_meta, on=["표본_번호", "문장"], how="left", validate="many_to_one")
    reference_all = cases[cases["어절_번호"].notna()].copy()
    reference = reference_all[reference_all["final_category"] != "분석 제외"].copy()
    solo = cases[cases["어절_번호"].isna()].copy()

    overall = summarize_group(reference)
    exact_mask = reference["final_category"] == "완전 일치"
    expression_mask = reference["final_subtype"] == "표현 선택 차이"
    accepted_mask = reference["final_category"].isin(["완전 일치", "부분 일치"])
    exact_expression_mask = exact_mask | expression_mask
    exact_ci = cluster_bootstrap_ci(reference, exact_mask)
    accepted_ci = cluster_bootstrap_ci(reference, accepted_mask)
    exact_expression_ci = cluster_bootstrap_ci(reference, exact_expression_mask)
    weighted_exact, weighted_accepted = design_weighted_rates(reference)

    print("# 교정 일치도 최종 분석")
    print(f"DB quick_check\t{integrity}")
    print(f"attempted_sentences\t{len(calls)}")
    print(f"successful_sentences\t{int((calls['status'] == 'success').sum())}")
    print(f"failed_sentences\t{int((calls['status'] != 'success').sum())}")
    print(f"reference_edits_after_ds\t{len(reference_all)}")
    print(f"reference_exclusions\t{int((reference_all['final_category'] == '분석 제외').sum())}")
    print(f"valid_reference_denominator\t{overall['n']}")
    print(f"exact\t{overall['exact_n']}\t{overall['exact_pct']:.2f}\tCI95 {exact_ci[0]:.2f}-{exact_ci[1]:.2f}")
    print(
        f"exact_plus_partial\t{overall['accepted_n']}\t{overall['accepted_pct']:.2f}\t"
        f"CI95 {accepted_ci[0]:.2f}-{accepted_ci[1]:.2f}"
    )
    exact_expression_n = int(exact_expression_mask.sum())
    print(
        f"exact_plus_expression_choice\t{exact_expression_n}\t"
        f"{pct(exact_expression_n, len(reference)):.2f}\t"
        f"CI95 {exact_expression_ci[0]:.2f}-{exact_expression_ci[1]:.2f}"
    )
    missed_ci = cluster_bootstrap_ci(reference, reference["final_subtype"] == "미탐지")
    inappropriate_ci = cluster_bootstrap_ci(reference, reference["final_subtype"] == "부적절 수정")
    print(f"missed\t{overall['missed_n']}\t{overall['missed_pct']:.2f}\tCI95 {missed_ci[0]:.2f}-{missed_ci[1]:.2f}")
    context_mask = (reference["final_subtype"] == "미탐지") & (reference["flag"] == "문맥_의존")
    context_n = int(context_mask.sum())
    pure_missed_n = overall["missed_n"] - context_n
    print(f"missed_context_dependent\t{context_n}\t{pct(context_n, overall['n']):.2f}")
    print(f"missed_pure\t{pure_missed_n}\t{pct(pure_missed_n, overall['n']):.2f}")
    print(f"inappropriate\t{overall['inappropriate_n']}\t{overall['inappropriate_pct']:.2f}\tCI95 {inappropriate_ci[0]:.2f}-{inappropriate_ci[1]:.2f}")
    no_context = reference[~context_mask]
    no_context_exact = int((no_context["final_category"] == "완전 일치").sum())
    no_context_accepted = int(no_context["final_category"].isin(["완전 일치", "부분 일치"]).sum())
    print(f"supp_no_context_denominator\t{len(no_context)}")
    print(f"supp_no_context_exact_pct\t{pct(no_context_exact, len(no_context)):.2f}")
    print(f"supp_no_context_exact_plus_partial_pct\t{pct(no_context_accepted, len(no_context)):.2f}")
    print(f"design_weighted_exact_pct\t{weighted_exact:.4f}")
    print(f"design_weighted_exact_plus_partial_pct\t{weighted_accepted:.4f}")
    print("reference_category_counts\t" + repr(Counter(zip(reference["final_category"], reference["final_subtype"]))))

    unclear_n = int(
        (
            (reference_all["final_category"] == "분석 제외")
            & (reference_all["final_subtype"] == "원문 판독·의도 불확실")
        ).sum()
    )
    denominator_with_unclear = len(reference) + unclear_n
    exact_n = int(overall["exact_n"])
    accepted_n = int(overall["accepted_n"])
    print("\n## 원문 불확실 사례 민감도")
    print(f"unclear_n\t{unclear_n}")
    print(
        "exact_range_pct\t"
        f"{pct(exact_n, denominator_with_unclear):.2f}-"
        f"{pct(exact_n + unclear_n, denominator_with_unclear):.2f}"
    )
    print(
        "exact_plus_partial_range_pct\t"
        f"{pct(accepted_n, denominator_with_unclear):.2f}-"
        f"{pct(accepted_n + unclear_n, denominator_with_unclear):.2f}"
    )

    print_group_table("한국어 등급별", reference, "한국어_등급")
    print_group_table("오류어절 수별", reference, "오류어절수")

    types = load_error_types()
    reference["오류유형"] = [
        types.get((int(sample_id), str(sentence), int(word_no)), "기타")
        for sample_id, sentence, word_no in reference[
            ["표본_번호", "문장", "어절_번호"]
        ].itertuples(index=False, name=None)
    ]
    print_error_type_table(reference)

    print("\n## 챗봇 단독 편집 양상")
    for (category, subtype), n in sorted(
        Counter(zip(solo["final_category"], solo["final_subtype"])).items(),
        key=lambda item: (str(item[0][0]), str(item[0][1])),
    ):
        print(f"{category}\t{subtype}\t{n}")
    successful = int((calls["status"] == "success").sum())
    # 두 축 방식: 분석 제외를 뺀 유효 챗봇 단독 편집이 위치 축의 과잉 수정 사건이고,
    # 품질 축은 같은 행의 final_subtype(표현 선택 차이/부적절 수정)으로 구분한다.
    valid_solo = solo[solo["final_category"].isin(["부분 일치", "불일치"])]
    acceptable_n = int((valid_solo["final_subtype"] == "표현 선택 차이").sum())
    harmful_n = int((valid_solo["final_subtype"] == "부적절 수정").sum())
    affected = valid_solo.drop_duplicates(["표본_번호", "문장"])
    print(f"overcorrection_events\t{len(valid_solo)}")
    print(f"overcorrection_per_100_sentences\t{len(valid_solo) / successful * 100:.2f}")
    print(f"overcorrection_acceptable\t{acceptable_n}\t{acceptable_n / successful * 100:.2f}")
    print(f"overcorrection_inappropriate\t{harmful_n}\t{harmful_n / successful * 100:.2f}")
    print(f"overcorrection_sentences_affected\t{len(affected)}\t{len(affected) / successful * 100:.2f}")

    print("\n## 판정 정합성 점검")
    checks = {
        "reference_rows_labeled_overcorrection": int(
            ((reference_all["final_subtype"] == "과잉 수정")).sum()
        ),
        "solo_rows_labeled_exact": int((solo["final_category"] == "완전 일치").sum()),
        "solo_rows_labeled_partial": int((solo["final_category"] == "부분 일치").sum()),
        "solo_rows_labeled_inappropriate": int((solo["final_subtype"] == "부적절 수정").sum()),
        "overcorrection_rows_flagged_corpus_omission": int(
            (
                (solo["final_subtype"] == "과잉 수정")
                & (solo["flag"] == "말뭉치_미주석_오류")
            ).sum()
        ),
    }
    for name, n in checks.items():
        print(f"{name}\t{n}")


if __name__ == "__main__":
    main()
