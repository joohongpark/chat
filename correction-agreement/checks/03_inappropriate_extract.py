"""최종 판정이 참조 편집 부적절 수정인 195건과 같은 문장의 챗봇 수정 전체, 판정 메모, 정정 근거를 모은다. 읽기 전용.
출력: 인자로 받은 경로에 TSV."""
import sqlite3, csv, sys
import os
from pathlib import Path
BASE = os.environ.get('JUDGMENT_DB_DIR', str(Path(__file__).resolve().parent.parent)) + '/'
# 검토용 목록(csv)이 있는 디렉터리. 말뭉치 문장이 들어 있어 저장소에는 포함하지 않는다.
REVIEW_DIR = os.environ.get('REVIEW_DIR', BASE).rstrip('/') + '/'
c = sqlite3.connect(f'file:{BASE}results.db?mode=ro', uri=True)
W = "model='gemma-4-31b-it' AND prompt_version='v1.4' AND 조건='rag'"
rows = c.execute(f"""SELECT 표본_번호, 문장, case_key, 원어절, 교정어절, 오류양상들, 챗봇_고칠곳, 챗봇_이렇게써요,
  IFNULL(note,''), IFNULL(decision_path,''), IFNULL(recheck_category,'')||'/'||IFNULL(recheck_subtype,''), IFNULL(recheck_note,'')
  FROM cases_view WHERE {W} AND ds_layer=0 AND case_key LIKE 'w:%' AND final_subtype='부적절 수정'
  ORDER BY 표본_번호, 문장, 어절_번호""").fetchall()
L = {(int(r['표본']), r['문장'], r['case_key']): r for r in csv.DictReader(open(REVIEW_DIR + '검토용_1차판정_정정목록_20261017.csv', encoding='utf-8-sig'))}
inc = {}
for r in csv.DictReader(open(REVIEW_DIR + '1차점검_불완전수정_20261017.csv', encoding='utf-8-sig')):
    inc[(r.get('표본') or r.get('표본_번호'), r.get('case_key'))] = r
out = csv.writer(open(sys.argv[1], 'w', encoding='utf-8'), delimiter='\t')
out.writerow(['no', '표본', 'key', '문장', '원어절', '참조', '오류양상', '챗봇고칠곳', '챗봇이렇게', '같은문장_챗봇수정', '메모', '경로', '재판정', '재판정메모', '정정점검', '정정근거'])
for i, r in enumerate(rows, 1):
    others = c.execute(f"""SELECT case_key, 챗봇_고칠곳, 챗봇_이렇게써요, final_subtype FROM cases_view WHERE {W} AND 표본_번호=? AND 문장=?
       AND 챗봇_고칠곳 IS NOT NULL AND 챗봇_고칠곳<>'' ORDER BY id""", (r[0], r[1])).fetchall()
    oth = '; '.join(f"{o[0][:2]}{o[1]}→{o[2]}" for o in others)
    lr = L.get((r[0], r[1], r[2]))
    out.writerow([i, *r[:8], oth, *r[8:], lr['점검'] if lr else '2단계/기존', (lr['근거'] if lr else '')])
print(len(rows))
