"""파서 수정으로 edit_cases가 재생성되면서 사라진 예비 판정을 복원한다.

기존 판정은 (모델, 프롬프트 판본, 조건, 표본 번호, 문장, 어절 번호, 원어절)로
현재 edit_cases 행에 다시 연결한다. 교정어절은 참조 캐시 정규화(띄어쓰기 등)로
값이 달라질 수 있어 매칭 키에서 제외한다. 유일하게 매칭되는 경우만 복원하고,
매칭되지 않거나 여러 건에 매칭되면 건너뛰고 보고한다.

사용법: python3 restore_preliminary_judgments.py 예비판정_기록_2026-08-12.csv
   model/prompt_version/조건 컬럼이 없는 csv(단일 판본만 내보낸 경우)는
   --model --prompt-version --condition 으로 지정한다.
"""
import argparse
import csv
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path", type=Path)
    ap.add_argument("--model", default=None)
    ap.add_argument("--prompt-version", default=None)
    ap.add_argument("--condition", default=None)
    args = ap.parse_args()
    csv_path = args.csv_path

    with csv_path.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["model"] = r.get("model") or args.model
        r["prompt_version"] = r.get("prompt_version") or args.prompt_version
        r["조건"] = r.get("조건") or args.condition
    print(f"{csv_path.name}: {len(rows)}건")

    conn = sqlite3.connect(HERE / "results.db")
    conn.row_factory = sqlite3.Row

    restored, skipped_ds, unmatched, ambiguous = 0, 0, [], []
    for r in rows:
        if not r["final_category"]:
            continue
        ej = int(r["어절_번호"]) if r["어절_번호"] not in ("", None) else None
        matches = conn.execute(
            "SELECT id, ds_layer, final_category, case_key, 표본_번호, 문장 FROM cases_view "
            "WHERE model=? AND prompt_version=? "
            "AND 조건=? AND 표본_번호=? AND 문장=? AND IFNULL(어절_번호,-1)=IFNULL(?,-1) "
            "AND IFNULL(원어절,'')=IFNULL(?,'')",
            (r["model"], r["prompt_version"], r["조건"], int(r["표본_번호"]), r["문장"],
             ej, r["원어절"] or None)
        ).fetchall()
        if len(matches) == 0:
            unmatched.append(r)
            continue
        if len(matches) > 1:
            ambiguous.append(r)
            continue
        row = matches[0]
        if row["ds_layer"] == 1:
            # 문체 층위(DS)는 판정 대상에서 분리되었으므로 옛 판정을 되살리지 않는다.
            skipped_ds += 1
            continue
        if row["final_category"] is not None:
            continue  # 이미 판정됨(다른 소스로 먼저 복원됐거나 재판정됨) — 덮어쓰지 않음
        conn.execute(
            "INSERT INTO judgments (model, prompt_version, 조건, 표본_번호, 문장, case_key, "
            "final_category, final_subtype, note, judged_at) VALUES (?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT DO UPDATE SET final_category=excluded.final_category, "
            "final_subtype=excluded.final_subtype, note=excluded.note, judged_at=excluded.judged_at",
            (r["model"], r["prompt_version"], r["조건"], row["표본_번호"], row["문장"],
             row["case_key"], r["final_category"], r["final_subtype"] or None,
             r["note"] or None, r["judged_at"] or None)
        )
        restored += 1

    conn.commit()
    print(f"복원: {restored}건 / DS 층위라 제외: {skipped_ds}건 / "
          f"미매칭: {len(unmatched)}건 / 중복매칭: {len(ambiguous)}건")
    for r in unmatched:
        print(f"  미매칭: 표본{r['표본_번호']} {r['원어절']!r}→{r['교정어절']!r} | {r['문장'][:30]}")
    for r in ambiguous:
        print(f"  중복매칭: 표본{r['표본_번호']} {r['원어절']!r}→{r['교정어절']!r} | {r['문장'][:30]}")
    conn.close()


if __name__ == "__main__":
    main()
