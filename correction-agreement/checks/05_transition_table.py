"""10/17 반영 전 백업 → 현재 DB 판정 전이표(참조 편집, 과잉 수정 후보). 읽기 전용."""
import sqlite3
from collections import Counter
import os
from pathlib import Path
BASE = os.environ.get('JUDGMENT_DB_DIR', str(Path(__file__).resolve().parent.parent)) + '/'
Q = """SELECT 표본_번호, 문장, case_key, final_category, IFNULL(final_subtype,'') FROM cases_view
WHERE model='gemma-4-31b-it' AND prompt_version='v1.4' AND 조건='rag' AND ds_layer=0"""
def load(n):
    c = sqlite3.connect(f'file:{BASE}{n}?mode=ro', uri=True)
    return {(a, b, k): (s if s else cat) for a, b, k, cat, s in c.execute(Q)}
o, n = load('results_pre_rules_20261017.db'), load('results.db')
for kind in ['w:', 'o:']:
    ks = [k for k in o if k[2].startswith(kind)]
    cats = sorted({o[k] for k in ks} | {n[k] for k in ks})
    print(f'## {kind} (행: 이전, 열: 현재)')
    print('이전\\현재\t' + '\t'.join(cats) + '\t합')
    t = Counter((o[k], n[k]) for k in ks)
    for a in cats:
        print(a + '\t' + '\t'.join(str(t[(a, b)]) for b in cats) + f"\t{sum(t[(a, b)] for b in cats)}")
    print('합\t' + '\t'.join(str(sum(t[(a, b)] for a in cats)) for b in cats))
