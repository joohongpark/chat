"""OpenSearch 인덱스 korean_test_0807 구축 (효율화 버전).

말뭉치 내용이 기존 korean_test_0301과 동일하므로 임베딩을 다시 계산하지 않는다.
대신:
  1. korean_test_0301 -> korean_test_0807 로 서버 사이드 reindex (임베딩/오류정보 그대로 복사)
  2. 새로 확정한 검증용 풀(stratified_split_written.py 결과, 문어 기준 9,579개) 기준으로
     in_rag 필드만 새로 계산해서 bulk update

_id 스킴은 원본 `인덱스 구축.ipynb`와 동일하게 `f"{표본번호}_{idx}"` (idx = 말뭉치_2024.parquet.gzip을
표본번호+문장으로 groupby한 순서, sort=True 기본값) 이므로, 문서 원문(original_text) 텍스트 매칭 없이
정확히 같은 방식으로 재현해서 _id -> in_rag 매핑을 만든다.

사전 조건: stratified_split_written.py를 먼저 실행해서 verification_pool.parquet이 있어야 한다.

실행:
    python3 scripts/build_index_0807.py
"""
import pandas as pd
from opensearchpy import OpenSearch, helpers

import os
from pathlib import Path

# 말뭉치와 파생 파일 위치. 저장소에는 포함하지 않는다(data/README.md 참조).
BASE = os.environ.get("CHAT_DATA_DIR", str(Path(__file__).resolve().parents[2] / "data")) + "/"
CORPUS_FILE = BASE + "말뭉치_2024.parquet.gzip"
SOURCE_INDEX = "korean_test_0301"
DEST_INDEX = "korean_test_0807"

client = OpenSearch(
    hosts=[{"host": os.environ.get("OPENSEARCH_HOST", "localhost"), "port": int(os.environ.get("OPENSEARCH_PORT", "9200"))}],
    http_auth=None,
    use_ssl=False,
    verify_certs=False,
)
print(f"OpenSearch: {client.info()['version']['number']}")

# ---------------------------------------------------------------------------
# 1. 새 검증용 풀 기준 in_rag 매핑 (_id -> bool) 만들기
# ---------------------------------------------------------------------------
verification_pool = pd.read_parquet(BASE + "verification_pool.parquet")
holdout_keys = set(zip(verification_pool["표본 번호"], verification_pool["문장"]))
print(f"홀드아웃(in_rag=False 대상) 문장: {len(holdout_keys):,}")

df = pd.read_parquet(CORPUS_FILE)
grouped = df.groupby(["표본 번호", "문장"])  # sort=True 기본값, 원본 인덱스 구축.ipynb와 동일 순서

id_to_in_rag = {}
for idx, (sample_id, sentence) in enumerate(grouped.groups.keys()):
    doc_id = f"{sample_id}_{idx}"
    id_to_in_rag[doc_id] = (sample_id, sentence) not in holdout_keys

print(f"_id -> in_rag 매핑 생성: {len(id_to_in_rag):,}건 "
      f"(False={sum(1 for v in id_to_in_rag.values() if not v):,})")

# ---------------------------------------------------------------------------
# 2. 소스 인덱스 매핑 그대로 복사해서 대상 인덱스 생성 후 reindex (임베딩 재계산 없음)
# ---------------------------------------------------------------------------
if client.indices.exists(index=DEST_INDEX):
    client.indices.delete(index=DEST_INDEX)
    print(f"기존 인덱스 '{DEST_INDEX}' 삭제 완료")

source_settings = client.indices.get(index=SOURCE_INDEX)[SOURCE_INDEX]
mappings = source_settings["mappings"]
settings = {
    k: v for k, v in source_settings["settings"]["index"].items()
    if k in ("knn", "analysis")
}
client.indices.create(index=DEST_INDEX, body={"settings": {"index": settings}, "mappings": mappings})
print(f"인덱스 '{DEST_INDEX}' 생성 완료 (소스 매핑 재사용)")

reindex_resp = client.reindex(
    body={"source": {"index": SOURCE_INDEX}, "dest": {"index": DEST_INDEX}},
    wait_for_completion=True,
    request_timeout=600,
)
print(f"reindex 완료: {reindex_resp.get('total')}건 (created={reindex_resp.get('created')})")

# ---------------------------------------------------------------------------
# 3. in_rag 필드 bulk update (새 기준 반영)
# ---------------------------------------------------------------------------
def gen_updates():
    for doc_id, in_rag in id_to_in_rag.items():
        yield {"_op_type": "update", "_index": DEST_INDEX, "_id": doc_id, "doc": {"in_rag": in_rag}}


success, errors = 0, []
for ok, item in helpers.streaming_bulk(client, gen_updates(), raise_on_error=False):
    if ok:
        success += 1
    else:
        errors.append(item)

print(f"in_rag 업데이트: 성공 {success:,} / 실패 {len(errors):,}")
if errors[:3]:
    print("실패 예시:", errors[:3])

client.indices.refresh(index=DEST_INDEX)
total = client.count(index=DEST_INDEX)["count"]
has_error_true = client.count(index=DEST_INDEX, body={"query": {"term": {"has_error": True}}})["count"]
in_rag_true = client.count(index=DEST_INDEX, body={"query": {"term": {"in_rag": True}}})["count"]
in_rag_false = client.count(index=DEST_INDEX, body={"query": {"term": {"in_rag": False}}})["count"]
print(f"전체 문서: {total:,}")
print(f"오류 문서(has_error=True): {has_error_true:,}")
print(f"in_rag=True: {in_rag_true:,} / in_rag=False: {in_rag_false:,}")
print(f"기대 holdout: {len(holdout_keys):,} / 실제 in_rag=False: {in_rag_false:,}")
