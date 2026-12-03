"""3-1 판정표 4판 생성. ② 확정은 지침 답이 있으면 지침 답, 없으면 프로그램 1차로 미리 채운다. 사용: python3 build_xlsx3.py 출력.xlsx guide_lines.json"""
import json, sys, re
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter

rows = json.load(open('items_v3.json')); sv = json.load(open('sent_v3.json')); sess = json.load(open('sessions_1016.json'))
guide = json.load(open(sys.argv[2]))
TOPIC = {'self_family': '자기소개와 가족', 'daily_routine': '하루 일과', 'weekend_hobby': '주말 활동과 취미'}
sk = {(s['P'], s['회기']): s for s in sess}
out = sys.argv[1]
wb = Workbook()
thin = Side(style='thin', color='BBBBBB'); border = Border(left=thin, right=thin, top=thin, bottom=thin)
hdr_fill = PatternFill('solid', fgColor='DDE6F0'); res_fill = PatternFill('solid', fgColor='FFF7E0')
flag_fill = PatternFill('solid', fgColor='FFF2A8'); gray_fill = PatternFill('solid', fgColor='E7E7E7'); sent_fill = PatternFill('solid', fgColor='EAF4E4')
wrap = Alignment(wrap_text=True, vertical='top')

# 지침 답으로 문장의 모든 항목이 문장 교체이면 문장 단위 세 칸은 해당 없음(지침 5절)
allrep = {}
for r in rows: allrep[r['문장키']] = allrep.get(r['문장키'], True) and r['지침답'] == '문장 교체'
def prefill(r):
    d = r['문장차이']
    if d == '(대응 문장 없음)' or allrep[r['문장키']]: return ('해당 없음',) * 3
    if d == '' or d.endswith('[모두 원문 그대로]'): return ('없음',) * 3
    return ('', '', '')
n_yellow = sum(1 for r in rows if r['확인표시'])
n_judge = sum(1 for r in rows if r['첫줄'] and prefill(r) == ('', '', ''))
guide = [(t.replace('{Y}', str(n_yellow)).replace('{N}', str(n_judge)), b) for t, b in guide]

# 1. 안내
ws = wb.active; ws.title = '안내'
for i, (t, b) in enumerate(guide, 1):
    c = ws.cell(row=i, column=1, value=t); c.alignment = wrap; c.font = Font(bold=b, size=12 if b else 11)
ws.column_dimensions['A'].width = 130

# 2. 판정표
ws = wb.create_sheet('판정표')
cols = [('번호', 6), ('참여자', 7), ('회기', 5), ('주제', 11), ('문장', 5), ('초고 문장', 32), ('고칠 곳', 15), ('이렇게 써요', 15), ('예시', 24),
        ('다시 쓴 문장(프로그램 대응)', 32), ('대응 근거', 9), ('항목 유형', 9), ('바뀐 부분', 12), ('② 1차(프로그램)', 13), ('② 1차 근거', 30), ('확인 표시', 11), ('예시 표시', 8), ('지침 참고', 28),
        ('② 확정', 14), ('① 적절성', 14), ('③ 결과', 10),
        ('프로그램이 찾은 변화(문장, 첫 줄에만)', 30), ('항목 밖 오류 해결', 10), ('항목 밖 새 오류', 10), ('내용 바꿈', 9),
        ('메모', 30), ('따로 덧붙인 예시', 22), ('초고 전체', 45), ('다시 쓴 글 전체', 45)]
RES = {'② 확정', '① 적절성', '③ 결과', '메모'}; SENT = {'항목 밖 오류 해결', '항목 밖 새 오류', '내용 바꿈'}
for j, (h, w) in enumerate(cols, 1):
    c = ws.cell(row=1, column=j, value=h); c.font = Font(bold=True); c.alignment = Alignment(wrap_text=True, vertical='center'); c.border = border
    c.fill = res_fill if h in RES else (sent_fill if h in SENT else hdr_fill)
    ws.column_dimensions[get_column_letter(j)].width = w
ws.row_dimensions[1].height = 42
sentno = {}
for i, r in enumerate(rows, 2):
    key = r['문장키']; sentno.setdefault(key, len(sentno) + 1)
    s = sk[(r['P'], r['회기'])]
    if r['첫줄']:
        d = r['문장차이']; pre = prefill(r)
    else:
        d = ''; pre = ('', '', '')
    vals = [i - 1, f"P{r['P']}", r['회기'], TOPIC.get(r['주제'], r['주제']), sentno[key], r['초고'], r['고칠곳'], r['수정안'], r['예시'],
            r['다시쓴문장'], r['대응근거'], r['항목유형'], r['바뀐부분'], r['행동1차'], r['근거'], r['확인표시'], r['예시표시'], r['지침참고'],
            r['지침답'] or r['행동1차'], '', '', d, pre[0], pre[1], pre[2], '', r['덧붙인예시'], s['초고'], s['다시쓴글']]
    for j, v in enumerate(vals, 1):
        c = ws.cell(row=i, column=j, value=v); c.alignment = wrap; c.border = border
        h = cols[j - 1][0]
        if h in SENT or h.startswith('프로그램이 찾은'):
            c.fill = sent_fill if r['첫줄'] else gray_fill
        elif h in RES: c.fill = res_fill
        elif r['확인표시']: c.fill = flag_fill
n = len(rows) + 1
L = {h: get_column_letter(j) for j, (h, _) in enumerate(cols, 1)}
def dv(col, items):
    v = DataValidation(type='list', formula1='"' + ','.join(items) + '"', allow_blank=True); ws.add_data_validation(v); v.add(f'{col}2:{col}{n}')
dv(L['② 확정'], ['수정안대로 고침', '다른 표현으로 고침', '고치지 않음', '지움', '문장 교체', '판정 보류'])
dv(L['① 적절성'], ['적절', '비오류 대상 지적(표현 차이)', '비오류 대상 지적(훼손)', '수정 방향 부적절', '판정 보류'])
dv(L['③ 결과'], ['성공', '부분', '비성공', '판정 보류', '해당 없음'])
for h in SENT: dv(L[h], ['있음', '없음', '해당 없음', '판정 보류'])
ws.freeze_panes = 'G2'; ws.auto_filter.ref = f'A1:{get_column_letter(len(cols))}{n}'

# 3. 회기별 글
ws2 = wb.create_sheet('회기별 글')
for j, (h, w) in enumerate([('참여자', 7), ('회기', 5), ('주제', 12), ('초고', 70), ('다시 쓴 글', 70)], 1):
    c = ws2.cell(row=1, column=j, value=h); c.font = Font(bold=True); c.fill = hdr_fill; ws2.column_dimensions[get_column_letter(j)].width = w
for i, s in enumerate(sess, 2):
    for j, v in enumerate([f"P{s['P']}", s['회기'], TOPIC.get(s['주제'], s['주제']), s['초고'], s['다시쓴글']], 1):
        c = ws2.cell(row=i, column=j, value=v); c.alignment = wrap
ws2.freeze_panes = 'D2'

# 4. 회기 단위(서술용)
ws3 = wb.create_sheet('회기 단위')
ws3['A1'] = '피드백이 없던 문장과 새 문장 (판정하지 않음. 프로그램이 찾은 것을 확인만 한다. 4.3에 수만 서술)'; ws3['A1'].font = Font(bold=True)
hd = [('참여자', 7), ('회기', 5), ('구분', 14), ('초고 문장', 50), ('다시 쓴 문장', 50), ('확인(맞음/틀림)', 12), ('메모', 30)]
for j, (h, w) in enumerate(hd, 1):
    c = ws3.cell(row=2, column=j, value=h); c.font = Font(bold=True); c.fill = hdr_fill; ws3.column_dimensions[get_column_letter(j)].width = w
norm = lambda t: re.sub(r'[\s.,!?。~\'"‘’“”:;()]', '', t or '')
k = 3
for s in sv['sess']:
    if s['kind'] == '피드백 없음':
        if s['r'] and norm(s['src']) == norm(s['r']): continue
        kind = '피드백 없음, 바뀜' if s['r'] else '피드백 없음, 빠짐'
    else: kind = '새 문장'
    for j, v in enumerate([f"P{s['P']}", s['회기'], kind, s['src'], s['r'] or ''], 1):
        c = ws3.cell(row=k, column=j, value=v); c.alignment = wrap
    k += 1
dv3 = DataValidation(type='list', formula1='"맞음,틀림"', allow_blank=True); ws3.add_data_validation(dv3); dv3.add(f'F3:F{k}')
ws3.freeze_panes = 'D3'

# 5. 집계
ws4 = wb.create_sheet('집계')
ws4['A1'] = '판정을 채우면 자동으로 세어진다.'; ws4['A1'].font = Font(bold=True)
r0 = 3
def block(title, col, cats, start, note=''):
    ws4.cell(row=start, column=1, value=title + note).font = Font(bold=True)
    for kk, cat in enumerate(cats, 1):
        ws4.cell(row=start + kk, column=1, value=cat)
        ws4.cell(row=start + kk, column=2, value=f'=COUNTIF(판정표!{col}2:{col}{n},A{start + kk})')
    return start + len(cats) + 2
r0 = block('② 행동 확정', L['② 확정'], ['수정안대로 고침', '다른 표현으로 고침', '고치지 않음', '지움', '문장 교체', '판정 보류'], r0, ' (분모 116)')
r0 = block('① 피드백 적절성', L['① 적절성'], ['적절', '비오류 대상 지적(표현 차이)', '비오류 대상 지적(훼손)', '수정 방향 부적절', '판정 보류'], r0)
r0 = block('③ 결과', L['③ 결과'], ['성공', '부분', '비성공', '판정 보류', '해당 없음'], r0)
r0 = block('예시 표시 (항목 수)', L['예시 표시'], ['Y', '다른 문장 예시', '따로 덧붙임'], r0)
for h in ['항목 밖 오류 해결', '항목 밖 새 오류', '내용 바꿈']:
    r0 = block(h + ' (문장 수)', L[h], ['있음', '없음', '해당 없음', '판정 보류'], r0)
ws4.column_dimensions['A'].width = 28; ws4.column_dimensions['B'].width = 10
wb.save(out); print('saved', out, '회기 단위 줄', k - 3, '노란 줄', n_yellow, '판정할 문장', n_judge)
