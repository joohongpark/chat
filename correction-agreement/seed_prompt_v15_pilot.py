"""프롬프트 v1.5(유사 사례 패턴 대조 확인 지시 추가) 효과 검증용 시드.

2.5 파일럿에 썼던 것과 동일한 10문장을, model=gemini-2.5-flash / prompt_version=v1.5로 시드한다.
(588, 8001처럼 v1.4에서 RAG 예시의 패턴을 놓쳤던 사례가 나아지는지 보기 위함)
"""
import sqlite3

import db

conn = sqlite3.connect(db.DB_PATH)
conn.row_factory = sqlite3.Row
rows = conn.execute(
    "SELECT DISTINCT 표본_번호, 문장, 한국어_등급, 오류어절수 "
    "FROM calls WHERE status='success' AND model='gemini-2.5-flash' AND prompt_version='v1.4'"
).fetchall()
conn.close()

sentences = [(r["표본_번호"], r["문장"], r["한국어_등급"], r["오류어절수"]) for r in rows]
print(f"대상 문장: {len(sentences)}건")

db.init_db()
n = db.seed_from_input(model="gemini-2.5-flash", prompt_version="v1.5", sentences=sentences)
print(f"새로 추가된 행: {n}")
