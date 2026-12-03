"""조건 B(동일 프롬프트 v1.4, 유사 사례 검색 미사용)를 gemma로 전수 시드한다.

논문 3.6.2 [P333]의 "유사 사례 검색 기능을 사용하지 않는 언어모델 단독 조건"에 해당한다.
조건 A(rag, v1.4)와 모델, 프롬프트, 디코딩 설정을 동일하게 두고 검색과 검색 결과 삽입만
제거하므로, 두 조건의 차이는 RAG 사용 여부 하나로 한정된다.

대상 문장은 input_sample.parquet의 분석 대상 3,186문장 전체로, 조건 A와 동일하다.
INSERT OR IGNORE이므로 반복 실행해도 안전하다.
"""
import sqlite3

import db

MODEL = "gemma-4-31b-it"
PROMPT_VERSION = "v1.4"

db.init_db()
n = db.seed_from_input(model=MODEL, prompt_version=PROMPT_VERSION,
                       conditions=("standalone",))
print(f"새로 추가된 pending 행: {n:,}")

conn = sqlite3.connect(db.DB_PATH)
conn.row_factory = sqlite3.Row
print("\n=== 시드 후 gemma 현황 ===")
for r in conn.execute(
        "SELECT 조건, prompt_version, status, COUNT(*) n FROM calls "
        "WHERE model=? GROUP BY 1,2,3 ORDER BY 1,2,3", (MODEL,)):
    print(f"  {r['조건']:11} {r['prompt_version']:8} {r['status']:8} {r['n']:5,}")

# A와 B의 대상 문장이 실제로 같은지 확인 (짝비교 전제)
a = {(r[0], r[1]) for r in conn.execute(
    "SELECT 표본_번호, 문장 FROM calls WHERE model=? AND 조건='rag' AND prompt_version='v1.4'", (MODEL,))}
b = {(r[0], r[1]) for r in conn.execute(
    "SELECT 표본_번호, 문장 FROM calls WHERE model=? AND 조건='standalone' AND prompt_version='v1.4'", (MODEL,))}
print(f"\n=== 짝비교 대상 확인 ===")
print(f"  A(rag) 대상 문장      : {len(a):,}")
print(f"  B(standalone) 대상 문장: {len(b):,}")
print(f"  교집합                : {len(a & b):,}")
print(f"  A에만 있음            : {len(a - b):,}")
print(f"  B에만 있음            : {len(b - a):,}")
conn.close()
