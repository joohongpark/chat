"""korean_test_0807의 in_rag 필드만 새 검증용 풀 기준으로 업데이트.

build_index_0807.py의 reindex 단계는 이미 완료됨(235,902건 복사 확인).
이 스크립트는 남은 in_rag bulk update 단계만 재실행한다.
"""
import pandas as pd
from opensearchpy import OpenSearch, helpers

import os
from pathlib import Path

# 말뭉치와 파생 파일 위치. 저장소에는 포함하지 않는다(data/README.md 참조).
BASE = os.environ.get("CHAT_DATA_DIR", str(Path(__file__).resolve().parents[2] / "data")) + "/"
CORPUS_FILE = BASE + "말뭉치_2024.parquet.gzip"
DEST_INDEX = "korean_test_0807"

client = OpenSearch(
    hosts=[{"host": os.environ.get("OPENSEARCH_HOST", "localhost"), "port": int(os.environ.get("OPENSEARCH_PORT", "9200"))}],
    http_auth=None,
    use_ssl=False,
    verify_certs=False,
    timeout=60,
)

verification_pool = pd.read_parquet(BASE + "verification_pool.parquet")
holdout_keys = set(zip(verification_pool["표본 번호"], verification_pool["문장"]))
print(f"홀드아웃(in_rag=False 대상) 문장: {len(holdout_keys):,}")

df = pd.read_parquet(CORPUS_FILE)
grouped = df.groupby(["표본 번호", "문장"])

id_to_in_rag = {}
for idx, (sample_id, sentence) in enumerate(grouped.groups.keys()):
    doc_id = f"{sample_id}_{idx}"
    id_to_in_rag[doc_id] = (sample_id, sentence) not in holdout_keys

print(f"_id -> in_rag 매핑: {len(id_to_in_rag):,}건 (False={sum(1 for v in id_to_in_rag.values() if not v):,})")


def gen_updates():
    for doc_id, in_rag in id_to_in_rag.items():
        yield {"_op_type": "update", "_index": DEST_INDEX, "_id": doc_id, "doc": {"in_rag": in_rag}}


success, fail = 0, 0
errors = []
for ok, item in helpers.streaming_bulk(client, gen_updates(), raise_on_error=False, chunk_size=1000, request_timeout=60):
    if ok:
        success += 1
    else:
        fail += 1
        if len(errors) < 5:
            errors.append(item)
    if success % 20000 == 0 and success > 0:
        print(f"진행: {success:,}건 완료")

print(f"in_rag 업데이트: 성공 {success:,} / 실패 {fail:,}")
if errors:
    print("실패 예시:", errors)

client.indices.refresh(index=DEST_INDEX)
total = client.count(index=DEST_INDEX)["count"]
in_rag_true = client.count(index=DEST_INDEX, body={"query": {"term": {"in_rag": True}}})["count"]
in_rag_false = client.count(index=DEST_INDEX, body={"query": {"term": {"in_rag": False}}})["count"]
print(f"전체: {total:,} / in_rag=True: {in_rag_true:,} / in_rag=False: {in_rag_false:,}")
print(f"기대 holdout: {len(holdout_keys):,}")
