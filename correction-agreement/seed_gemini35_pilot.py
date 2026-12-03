"""2.5 파일럿에 썼던 것과 동일한 10문장을 gemini-3.5-flash로 비교 테스트하기 위한 시드."""
import sqlite3
from pathlib import Path

import db

HERE = Path(__file__).resolve().parent
conn = sqlite3.connect(db.DB_PATH)
conn.row_factory = sqlite3.Row
rows = conn.execute(
    "SELECT DISTINCT 표본_번호, 문장, 한국어_등급, 오류어절수 "
    "FROM calls WHERE status='success' AND model='gemini-2.5-flash'"
).fetchall()
conn.close()

sentences = [(r["표본_번호"], r["문장"], r["한국어_등급"], r["오류어절수"]) for r in rows]
print(f"대상 문장: {len(sentences)}건")

db.init_db()
n = db.seed_from_input(model="gemini-3.5-flash", sentences=sentences)
print(f"새로 추가된 행: {n}")
