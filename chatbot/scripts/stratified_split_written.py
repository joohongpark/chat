"""문어 자료 오류 문장 층화추출 — 논문 3.6.2 기준.

모집단: 문어 자료의 오류 주석 문장 (47,905개)
층: 오류유형조합 x 한국어등급 (정보 없음 포함, 별도 층 유지)
검증용: 층별 20% 추출 (시드 42) -> 9,579개
최종분석대상: 검증용 중 초급(1,2급) + 오류어절 1~2개 -> ~3,186개
RAG 참조용: 검증용을 제외한 나머지 (38,326개)

실행:
    python3 scripts/stratified_split_written.py

출력 (이 스크립트와 같은 디렉토리):
    population_written_errors.parquet   전체 모집단 (47,905)
    verification_pool.parquet           검증용 (9,579) — in_rag=False 대상
    rag_reference_pool.parquet          RAG 참조용 (38,326) — in_rag=True 대상
    final_analysis_target.parquet       최종분석대상 (~3,186) — 실제 챗봇 호출 대상
"""
import pandas as pd

import os
from pathlib import Path

# 말뭉치와 파생 파일 위치. 저장소에는 포함하지 않는다(data/README.md 참조).
BASE = os.environ.get("CHAT_DATA_DIR", str(Path(__file__).resolve().parents[2] / "data")) + "/"
CORPUS_FILE = BASE + "말뭉치_2024.parquet.gzip"
RANDOM_SEED = 42

df = pd.read_parquet(CORPUS_FILE)

written = df[df["자료 유형"] == "문어"]
err_written = written[(written["오류 양상"].astype(str) != "0") & (written["오류 양상"].notna())]

sent_err_types = (
    err_written.groupby(["표본 번호", "문장"])["오류 양상"]
    .apply(lambda x: ";".join(sorted(set(";".join(x.astype(str).unique()).split(";")))))
    .reset_index(name="오류유형조합")
)
grade_map = err_written[["표본 번호", "문장", "한국어 등급"]].drop_duplicates(subset=["표본 번호", "문장"])
word_err_counts = (
    err_written.groupby(["표본 번호", "문장"])["어절 번호"]
    .nunique()
    .reset_index(name="오류어절수")
)

pop = (
    sent_err_types
    .merge(grade_map, on=["표본 번호", "문장"], how="left")
    .merge(word_err_counts, on=["표본 번호", "문장"], how="left")
)
print(f"모집단(문어, 오류주석 있는 고유 문장): {len(pop):,}")

pop["층"] = pop["오류유형조합"] + "__" + pop["한국어 등급"].astype(str)
print(f"층 개수: {pop['층'].nunique()}")

verification_pool = pop.groupby("층", group_keys=False).apply(
    lambda g: g.sample(frac=0.2, random_state=RANDOM_SEED)
)
print(f"검증용 풀: {len(verification_pool):,}")

verification_keys = set(zip(verification_pool["표본 번호"], verification_pool["문장"]))
pop["_key"] = list(zip(pop["표본 번호"], pop["문장"]))
rag_reference_pool = pop[~pop["_key"].isin(verification_keys)].drop(columns=["_key"])
print(f"RAG 참조용 풀: {len(rag_reference_pool):,}")

final_analysis_target = verification_pool[
    (verification_pool["한국어 등급"].isin(["1급", "2급"]))
    & (verification_pool["오류어절수"] >= 1)
    & (verification_pool["오류어절수"] <= 2)
]
print(f"최종분석대상: {len(final_analysis_target):,}")

pop.drop(columns=["_key"], errors="ignore").to_parquet(BASE + "population_written_errors.parquet", index=False)
verification_pool.to_parquet(BASE + "verification_pool.parquet", index=False)
rag_reference_pool.to_parquet(BASE + "rag_reference_pool.parquet", index=False)
final_analysis_target.to_parquet(BASE + "final_analysis_target.parquet", index=False)
print("저장 완료")
