"""gemma 외 모델의 조건 B(동일 프롬프트, RAG 미적용)를 조건 A와 같은 문장에 시드한다.

모델 선정 근거를 실측으로 제시하려면 모델마다 A와 B가 같은 문장에 대해 있어야 한다.
무료 한도가 모델별로 다르므로(2.5/3.5-flash 일 20회, 3.1-flash-lite 일 500회) 우선
조건 A가 이미 성공한 문장에 대해 조건 B를 채운다.
"""
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import db  # noqa: E402

MODELS = ["gemini-2.5-flash", "gemini-3.1-flash-lite", "gemini-3.5-flash"]
PROMPT = "v1.4"

conn = sqlite3.connect(db.DB_PATH)
conn.row_factory = sqlite3.Row
db.init_db()

for model in MODELS:
    rows = conn.execute(
        "SELECT DISTINCT 표본_번호, 문장, 한국어_등급, 오류어절수 FROM calls "
        "WHERE model=? AND 조건='rag' AND prompt_version=? AND status='success'",
        (model, PROMPT)).fetchall()
    sentences = [(r["표본_번호"], r["문장"], r["한국어_등급"], r["오류어절수"]) for r in rows]
    added = db.seed_from_input(model=model, prompt_version=PROMPT,
                               sentences=sentences, conditions=("standalone",))
    print(f"{model:24} A성공 {len(sentences):3}문장 -> B 신규 시드 {added:3}건")

print("\n=== 시드 후 gemma 외 모델의 v1.4 현황 ===")
for r in conn.execute(
        "SELECT model, 조건, status, COUNT(*) n FROM calls "
        "WHERE model != 'gemma-4-31b-it' AND prompt_version=? "
        "GROUP BY 1,2,3 ORDER BY 1,2,3", (PROMPT,)):
    print(f"  {r['model']:24} {r['조건']:11} {r['status']:8} {r['n']:5,}")
conn.close()
