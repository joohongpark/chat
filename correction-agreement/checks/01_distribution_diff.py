"""현재 results.db와 10/17 반영 전 백업(results_pre_rules_20261017.db)의 판정 분포를 비교한다. 읽기 전용."""
import sqlite3
from collections import Counter
import os
from pathlib import Path
BASE = os.environ.get('JUDGMENT_DB_DIR', str(Path(__file__).resolve().parent.parent)) + '/'
Q = """SELECT case_key, final_category, final_subtype, flag FROM cases_view
WHERE model='gemma-4-31b-it' AND prompt_version='v1.4' AND 조건='rag' AND ds_layer=0"""
def load(name):
    c = sqlite3.connect(f'file:{BASE}{name}?mode=ro', uri=True)
    return c.execute(Q).fetchall()
for name in ['results_pre_rules_20261017.db', 'results.db']:
    rows = load(name)
    print('==', name, len(rows))
    for kind in ['w:', 'o:']:
        cnt = Counter((r[1], r[2]) for r in rows if r[0].startswith(kind))
        print(kind, sum(cnt.values()))
        for k, v in sorted(cnt.items(), key=lambda x: str(x)):
            print('   ', k, v)
