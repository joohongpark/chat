"""확정된 검토 필요 사례를 자료 적격성에 따른 분석 제외로 전환한다.

대상은 본 분석(gemma v1.4 RAG, DS 제외)의 2026-08-29 검토 필요 298건이다.
문장의 언어적 타당성을 새로 판정하지 않고, 연구자가 이미 남긴 판정 메모와 사례 유형을
최종 분석용 제외 사유로 옮긴다. 기본 실행은 미리보기만 하며 ``--apply`` 때만 DB를 바꾼다.
"""
from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from judgment_db import get_connection


MODEL = "gemma-4-31b-it"
PROMPT_VERSION = "v1.4"
CONDITION = "rag"
EXPECTED = {
    "말뭉치 미주석 오류": 122,
    "참조 교정 오류": 147,
    "참조 주석 결함": 12,
    "원문 판독·의도 불확실": 17,
}

# 앞선 수동 정리에서 원문 판독, 의도 또는 문맥 불확실로 분리한 메모 표현이다.
UNCLEAR_NOTE = re.compile("원문|애매|판정 불가|뭐가 맞|의미|인식|이해 불가")
ANNOTATION_NOTE = re.compile("주석|중복|동일|변화가 없|무효|원형")


def exclusion_reason(row) -> str:
    note = row["note"] or ""
    if UNCLEAR_NOTE.search(note):
        return "원문 판독·의도 불확실"
    if row["case_key"].startswith("o:"):
        return "말뭉치 미주석 오류"
    if row["원어절"] == row["교정어절"] or ANNOTATION_NOTE.search(note):
        return "참조 주석 결함"
    return "참조 교정 오류"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="검증 후 DB에 실제 반영")
    parser.add_argument(
        "--audit-csv",
        type=Path,
        default=Path("analysis_exclusion_mapping_20260829.csv"),
    )
    args = parser.parse_args()

    conn = get_connection()
    rows = conn.execute(
        """
        SELECT 표본_번호, 문장, case_key, 원어절, 교정어절,
               챗봇_고칠곳, 챗봇_이렇게써요, note
        FROM cases_view
        WHERE model=? AND prompt_version=? AND 조건=? AND ds_layer=0
          AND final_category='검토 필요'
        ORDER BY 표본_번호, 문장, case_key
        """,
        (MODEL, PROMPT_VERSION, CONDITION),
    ).fetchall()

    if len(rows) != sum(EXPECTED.values()):
        raise SystemExit(f"중단: 검토 필요가 298건이어야 하나 현재 {len(rows)}건입니다.")

    mapped = [(row, exclusion_reason(row)) for row in rows]
    counts = Counter(reason for _, reason in mapped)
    if dict(counts) != EXPECTED:
        raise SystemExit(f"중단: 예상 대응 {EXPECTED}와 실제 대응 {dict(counts)}가 다릅니다.")

    with args.audit_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "표본_번호", "문장", "case_key", "원어절", "교정어절",
            "챗봇_고칠곳", "챗봇_이렇게써요", "기존_메모", "분석_제외_사유",
        ])
        for row, reason in mapped:
            writer.writerow([
                row["표본_번호"], row["문장"], row["case_key"],
                row["원어절"], row["교정어절"], row["챗봇_고칠곳"],
                row["챗봇_이렇게써요"], row["note"], reason,
            ])

    print(f"대상 {len(rows):,}건 (apply={args.apply})")
    for reason in EXPECTED:
        print(f"  {reason}: {counts[reason]:,}건")
    print(f"감사 CSV: {args.audit_csv.resolve()}")

    if not args.apply:
        conn.close()
        return

    now = datetime.now(timezone.utc).isoformat()
    with conn:
        for row, reason in mapped:
            conn.execute(
                """
                UPDATE judgments
                   SET final_category='분석 제외', final_subtype=?,
                       decision_path=?, judged_at=?
                 WHERE model=? AND prompt_version=? AND 조건=?
                   AND 표본_번호=? AND 문장=? AND case_key=?
                """,
                (
                    reason, f"자료 적격성 판정: {reason}", now,
                    MODEL, PROMPT_VERSION, CONDITION,
                    row["표본_번호"], row["문장"], row["case_key"],
                ),
            )

    remaining = conn.execute(
        """
        SELECT COUNT(*) FROM cases_view
        WHERE model=? AND prompt_version=? AND 조건=? AND ds_layer=0
          AND final_category='검토 필요'
        """,
        (MODEL, PROMPT_VERSION, CONDITION),
    ).fetchone()[0]
    conn.close()
    if remaining:
        raise SystemExit(f"반영 후에도 검토 필요 {remaining}건이 남았습니다.")
    print("반영 완료: 검토 필요 0건")


if __name__ == "__main__":
    main()
