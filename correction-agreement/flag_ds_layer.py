"""edit_cases에 문체 층위(DS) 플래그를 단다.

말뭉치는 구어체/문어체 혼용을 문법 오류와 구별되는 담화 층위 오류(DS)로 주석한다
(국립국어원 2020 보고서 164, 222쪽). 해당 어절의 모든 오류 행이 DS 층위를 포함하면
순수 문체 교정으로 보고 ds_layer=1을 단다. 이 사례들은 교정 일치도 판정 대상에서
분리해 별도 집계한다(2026-08-14 확정). DS와 다른 층위가 섞인 어절은 문법 오류를
포함하므로 판정 대상에 남긴다(ds_layer=0).

여러 번 실행해도 안전하다 — 매번 전체를 다시 계산해 덮어쓴다.
"""
import os
import sqlite3
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("CHAT_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
CORPUS_PATH = DATA_DIR / "말뭉치_2024.parquet.gzip"


def pure_ds_keys() -> set:
    df = pd.read_parquet(
        CORPUS_PATH,
        columns=["표본 번호", "문장", "어절 번호", "오류 양상", "오류 층위"])
    err = df[df["오류 양상"].astype(str) != "0"].copy()
    err["is_ds"] = err["오류 층위"].astype(str).str.contains("DS")
    flag = err.groupby(["표본 번호", "문장", "어절 번호"])["is_ds"].all()
    return set(flag[flag].index)


def main() -> None:
    keys = pure_ds_keys()
    print(f"말뭉치의 순수 DS 어절: {len(keys):,}개")

    conn = sqlite3.connect(HERE / "results.db")
    cols = [r[1] for r in conn.execute("PRAGMA table_info(edit_cases)")]
    if "ds_layer" not in cols:
        conn.execute("ALTER TABLE edit_cases ADD COLUMN ds_layer INTEGER NOT NULL DEFAULT 0")
        print("ds_layer 컬럼 추가")

    conn.execute("UPDATE edit_cases SET ds_layer=0")
    rows = conn.execute(
        "SELECT id, 표본_번호, 문장, 어절_번호 FROM edit_cases WHERE 어절_번호 IS NOT NULL"
    ).fetchall()
    ds_ids = [r[0] for r in rows if (r[1], r[2], r[3]) in keys]
    conn.executemany("UPDATE edit_cases SET ds_layer=1 WHERE id=?", [(i,) for i in ds_ids])
    conn.commit()

    print(f"edit_cases {len(rows):,}건 중 ds_layer=1: {len(ds_ids):,}건")
    for r in conn.execute(
            "SELECT model, prompt_version, 조건, COUNT(*) n, "
            "SUM(CASE WHEN 챗봇_고칠곳 IS NULL THEN 1 ELSE 0 END) 무수정 "
            "FROM edit_cases WHERE ds_layer=1 GROUP BY model, prompt_version, 조건"):
        print(f"  {r[0]} {r[1]} {r[2]}: {r[3]}건 (챗봇 무수정 {r[4]})")
    conn.close()


if __name__ == "__main__":
    main()
