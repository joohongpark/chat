"""기존에 rag 조건으로 성공한 (model, 문장) 조합과 동일한 대상에 범용 조건(prompt_version=generic)을 시드한다.

범용 조건은 RAG 호출 자체를 안 하므로 조건 컬럼은 'standalone'으로 저장한다(기술적으로 유사 사례 검색이
없다는 뜻일 뿐, 우리 챗봇의 '조건 B'와는 다른 세 번째 축이며 prompt_version='generic'으로 구분한다).
"""
import sqlite3

import db

conn = sqlite3.connect(db.DB_PATH)
conn.row_factory = sqlite3.Row
rows = conn.execute(
    "SELECT DISTINCT 표본_번호, 문장, 한국어_등급, 오류어절수, model "
    "FROM calls WHERE 조건='rag' AND status='success'"
).fetchall()
conn.close()

by_model: dict[str, list[tuple]] = {}
for r in rows:
    by_model.setdefault(r["model"], []).append(
        (r["표본_번호"], r["문장"], r["한국어_등급"], r["오류어절수"])
    )

db.init_db()
total = 0
for model, sentences in by_model.items():
    n = db.seed_from_input(model=model, prompt_version="generic", sentences=sentences, conditions=("standalone",))
    print(f"{model}: {len(sentences)}문장 대상, 새로 추가된 행 {n}")
    total += n
print(f"전체 새로 추가: {total}")
