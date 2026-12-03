"""정정 건수 대조: 10/17 반영 전 백업 vs 현재 DB, 정정목록 262건, apply_rules 578건. 읽기 전용."""
import sqlite3, csv
from collections import Counter
import os
from pathlib import Path
BASE = os.environ.get('JUDGMENT_DB_DIR', str(Path(__file__).resolve().parent.parent)) + '/'
# 검토용 목록(csv)이 있는 디렉터리. 말뭉치 문장이 들어 있어 저장소에는 포함하지 않는다.
REVIEW_DIR = os.environ.get('REVIEW_DIR', BASE).rstrip('/') + '/'
Q = """SELECT 표본_번호, 문장, case_key, final_category, IFNULL(final_subtype,''), IFNULL(flag,'') FROM cases_view
WHERE model='gemma-4-31b-it' AND prompt_version='v1.4' AND 조건='rag' AND ds_layer=0"""
def load(name):
    c = sqlite3.connect(f'file:{BASE}{name}?mode=ro', uri=True)
    return {(r[0], r[1], r[2]): r[3:] for r in c.execute(Q)}
old = load('results_pre_rules_20261017.db'); new = load('results.db')
assert old.keys() == new.keys()
def lab(v): return v[0] + ('/' + v[1] if v[1] else '')
changed = {k for k in old if old[k] != new[k]}
changed_cat = {k for k in old if old[k][:2] != new[k][:2]}
flag_only = changed - changed_cat
print('바뀐 행(범주,세부,flag 중 하나라도)', len(changed), ' 범주/세부 변경', len(changed_cat), ' flag만 변경', len(flag_only))
for kind in ['w:', 'o:']:
    print(kind, '범주/세부 변경', sum(1 for k in changed_cat if k[2].startswith(kind)),
          ' flag만', sum(1 for k in flag_only if k[2].startswith(kind)))
# apply_rules csv
ar = list(csv.DictReader(open(BASE + 'apply_rules_20261017.csv', encoding='utf-8')))
ark = {(int(r['표본_번호']), r['문장'], r['case_key']) for r in ar}
print('apply_rules 행', len(ar), '고유키', len(ark), ' 바뀌지 않은 행(제안=기존)', sum(1 for k in ark if k not in changed))
print('apply_rules 밖에서 바뀐 행', len(changed - ark))
# 262 list
L = list(csv.DictReader(open(REVIEW_DIR + '검토용_1차판정_정정목록_20261017.csv', encoding='utf-8-sig')))
def key262(r):
    return (int(r['표본']), r['문장'], r['case_key'])
k262 = {key262(r): r for r in L}
print('262 고유키', len(k262), ' DB에 있음', sum(1 for k in k262 if k in old), ' apply_rules에 있음', sum(1 for k in k262 if k in ark))
def norm(s):
    s = s.replace(' [문맥 의존]', '')
    return s
first_ok = sum(1 for k, r in k262.items() if lab(old[k]) == r['1차 판정'])
print('262 중 1차 판정이 백업 값과 같음', first_ok)
same_final = Counter()
for k, r in k262.items():
    prop = norm(r['정정안']); fin = lab(new[k])
    same_final['정정안=현재' if prop == fin else f'다름: {prop} -> 현재 {fin}'] += 1
for x, v in same_final.most_common(): print('   ', x, v)
# 2단계(규칙 적용) = 바뀐 행 중 262 밖
stage2 = [k for k in changed if k not in k262]
print('262 밖에서 바뀐 행', len(stage2))
for kind in ['w:', 'o:']:
    s = [k for k in stage2 if k[2].startswith(kind)]
    sc = [k for k in s if k in changed_cat]
    print(kind, len(s), ' 범주/세부 변경', len(sc), ' flag만', len(s) - len(sc))
    print('   전이:', Counter((lab(old[k]), lab(new[k])) for k in sc).most_common())
# 262 안에서 2단계로 다시 바뀐 것 = 정정안과 현재가 다른 것(위)
# 이중집계 통합
integ = [k for k in old if new[k][1] == '참조 위치 통합']
print('참조 위치 통합 현재', len(integ), ' 이전 값:', Counter(lab(old[k]) for k in integ))
# 부적절 수정 흐름(참조)
ref = [k for k in old if k[2].startswith('w:')]
print('참조 부적절 수정: 이전', sum(old[k][1]=='부적절 수정' for k in ref), '현재', sum(new[k][1]=='부적절 수정' for k in ref))
print('  현재 부적절의 이전 값:', Counter(lab(old[k]) for k in ref if new[k][1]=='부적절 수정').most_common())
print('  이전 부적절의 현재 값:', Counter(lab(new[k]) for k in ref if old[k][1]=='부적절 수정').most_common())
inap_now = [k for k in ref if new[k][1]=='부적절 수정']
print('  현재 부적절 195 중 262목록', sum(k in k262 for k in inap_now), ' 262 밖에서 들어온 것', sum((k not in k262) and old[k][1]!='부적절 수정' for k in inap_now))
# 제외 사유만 변경
excl_only = [k for k in changed_cat if k[2].startswith('w:') and old[k][0]=='분석 제외' and new[k][0]=='분석 제외']
print('참조: 분석 제외 안에서 사유만 변경', len(excl_only), Counter((old[k][1], new[k][1]) for k in excl_only))
excl_only2 = [k for k in excl_only if k not in k262]
print('   그 가운데 262 밖', len(excl_only2))
# 분모
print('분모 이전', sum(old[k][0]!='분석 제외' for k in ref), '현재', sum(new[k][0]!='분석 제외' for k in ref))
# 두 단계에서 모두 바뀐 참조 편집
for k, r in k262.items():
    if norm(r['정정안']) != lab(new[k]):
        print('두 단계 모두 변경:', k[0], k[2], lab(old[k]), '->', r['정정안'], '->', lab(new[k]))
# 2단계에서 부적절 수정이 된 참조 편집
for k in stage2:
    if new[k][1] == '부적절 수정' and k[2].startswith('w:'):
        print('2단계 부적절:', k[0], k[2], lab(old[k]))
# 1.40%, 5.06% 확인
print('1.40 =', round(53/3792*100, 2), ' 5.06 =', round(195/3850*100, 2))
