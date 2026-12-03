"""3-1 판정표 집계 (지침 4판 8절). 사용: python aggregate3.py 판정표.xlsx 출력.md
생성형 AI를 쓰지 않는 단순 집계다."""
import sys, collections
from openpyxl import load_workbook

src, out = sys.argv[1], sys.argv[2]
wb = load_workbook(src, data_only=True)
ws = wb['판정표']
H = [c.value for c in ws[1]]
ix = {h: i for i, h in enumerate(H)}
def col(r, name): return r[ix[name]]
rows = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0] is not None]

S_, T_, U_ = '② 확정', '① 적절성', '③ 결과'
SC = ['수정안대로 고침', '다른 표현으로 고침', '고치지 않음', '지움', '문장 교체', '판정 보류']
TC = ['적절', '비오류 대상 지적(표현 차이)', '비오류 대상 지적(훼손)', '수정 방향 부적절', '판정 보류']
UC = ['성공', '부분', '비성공', '판정 보류']
FIX = SC[:2]
L = []
def p(*a): L.append(' '.join(str(x) for x in a))
def pct(a, b): return f'{a} ({a / b * 100:.1f}%)' if b else f'{a} (-)'
def dist(title, rs, key, cats):
    n = len(rs); c = collections.Counter(key(r) for r in rs)
    p(f'\n### {title} (분모 {n})\n'); p('| 범주 | 항목 수 |'); p('|---|---|')
    for k in cats: p(f'| {k} | {pct(c[k], n)} |')
    extra = set(c) - set(cats)
    if extra: p(f'\n(범주 밖 값: {dict((k, c[k]) for k in extra)})')
def cross(title, rs, rk, rc, ck, cc):
    p(f'\n### {title}\n'); p('| | ' + ' | '.join(cc) + ' | 계 |'); p('|---' * (len(cc) + 2) + '|')
    for a in rc:
        sub = [r for r in rs if rk(r) == a]
        if not sub: continue
        p(f'| {a} | ' + ' | '.join(str(sum(ck(r) == b for r in sub)) for b in cc) + f' | {len(sub)} |')
    p('| 계 | ' + ' | '.join(str(sum(ck(r) == b for r in rs)) for b in cc) + f' | {len(rs)} |')

sp = lambda r: '띄어쓰기' in str(col(r, '항목 유형') or '')
people = sorted({col(r, '참여자') for r in rows}, key=lambda x: int(x[1:]))
sess = {(col(r, '참여자'), col(r, '회기')) for r in rows}
p(f'# 3-1 반영 양상 집계\n\n원자료: `{src.split("/")[-1]}`\n')
p(f'참여자 {len(people)}명, 피드백을 받은 회기 {len(sess)}개, 피드백 항목 {len(rows)}개, 띄어쓰기 항목 {sum(map(sp, rows))}개')

p('\n## 1. ② 행동')
dist('전체', rows, lambda r: col(r, S_), SC)
nh = [r for r in rows if col(r, S_) != '판정 보류']
dist('판정 보류 제외', nh, lambda r: col(r, S_), SC[:-1])
dist('띄어쓰기 항목 제외', [r for r in rows if not sp(r)], lambda r: col(r, S_), SC)
hold = [r for r in rows if col(r, S_) == '판정 보류']
p('\n판정 보류 항목: ' + (', '.join(f'{r[0]}({col(r, "메모") or ""})' for r in hold) or '없음'))

p('\n## 2. ① 적절성')
dist('전체', rows, lambda r: col(r, T_), TC)
cross('① × ② 교차', rows, lambda r: col(r, T_), TC, lambda r: col(r, S_), SC)

p('\n## 3. ③ 결과')
fx = [r for r in rows if col(r, S_) in FIX]
fh = [r for r in fx if col(r, U_) == '판정 보류']
p(f'\n분모: ②가 수정안대로 고침이나 다른 표현으로 고침인 항목 {len(fx)}개, 그 가운데 ③ 판정 보류 {len(fh)}개, 판정한 항목 {len(fx) - len(fh)}개')
bad = [r for r in rows if col(r, S_) not in FIX and col(r, U_) != '해당 없음']
if bad: p('\n(확인 필요: ②가 고침이 아닌데 ③이 해당 없음이 아닌 항목 ' + ', '.join(str(r[0]) for r in bad) + ')')
cross('① × ③ (수정안대로 고침)', [r for r in fx if col(r, S_) == FIX[0]], lambda r: col(r, T_), TC, lambda r: col(r, U_), UC)
cross('① × ③ (다른 표현으로 고침)', [r for r in fx if col(r, S_) == FIX[1]], lambda r: col(r, T_), TC, lambda r: col(r, U_), UC)
ok = [r for r in fx if col(r, T_) == '적절' and col(r, U_) != '판정 보류']
dist('오류 해결 지표: ①이 적절인 항목 한정', ok, lambda r: col(r, U_), UC[:3])

p('\n## 4. 부적절한 피드백과 결과')
for t in ['수정 방향 부적절', '비오류 대상 지적(훼손)']:
    a = [r for r in rows if col(r, T_) == t]
    b = [r for r in a if col(r, S_) == FIX[0]]
    c = [r for r in b if col(r, U_) == '비성공']
    p(f'- {t} {len(a)}개 가운데 수정안대로 고침 {len(b)}개({", ".join(str(r[0]) for r in b)}), 그 가운데 ③ 비성공 {len(c)}개({", ".join(str(r[0]) for r in c)})')
d = [r for r in rows if col(r, T_) == '수정 방향 부적절' and col(r, U_) == '성공']
p(f'- 수정 방향 부적절인데 ③ 성공: {len(d)}개({", ".join(str(r[0]) for r in d)})')
p('- 비성공 항목에 수정안과 같은 오류가 나타났는지는 메모로 확인한다(위 번호).')

p('\n## 5. 예시 표시')
ex = collections.Counter(col(r, '예시 표시') or '없음' for r in rows)
p('\n| 예시 표시 | 항목 수 | 초고 문장 수 | 학습자 수 |'); p('|---|---|---|---|')
for k in ex:
    sub = [r for r in rows if (col(r, '예시 표시') or '없음') == k]
    p(f'| {k} | {len(sub)} | {len({(col(r, "참여자"), col(r, "회기"), col(r, "문장")) for r in sub})} | {len({col(r, "참여자") for r in sub})} |')
cross('예시 표시 × ②', rows, lambda r: col(r, '예시 표시') or '없음', list(ex), lambda r: col(r, S_), SC)

p('\n## 6. 문장 단위 변화 (초고 문장 수)')
WN = ['항목 밖 오류 해결', '항목 밖 새 오류', '내용 바꿈']
first = {}
for r in rows:
    k = (col(r, '참여자'), col(r, '회기'), col(r, '문장'))
    first.setdefault(k, r)
p(f'\n피드백을 받은 초고 문장 {len(first)}개')
p('\n| 칸 | 있음 | 없음 | 해당 없음 | 판정 보류 | 있음 비율(분모) |'); p('|---|---|---|---|---|---|')
for w in WN:
    c = collections.Counter(col(r, w) for r in first.values())
    den = c['있음'] + c['없음']
    p(f'| {w} | {c["있음"]} | {c["없음"]} | {c["해당 없음"]} | {c["판정 보류"]} | {pct(c["있음"], den) if den else "-"} ({den}) |')
p('\n비율의 분모는 해당 없음과 판정 보류를 뺀 문장 수다. 한 문장이 여러 칸에 들 수 있다.')

p('\n## 7. 학습자별 ② 분포')
p('\n| 참여자 | ' + ' | '.join(SC) + ' | 계 |'); p('|---' * (len(SC) + 2) + '|')
for pp in people:
    sub = [r for r in rows if col(r, '참여자') == pp]
    p(f'| {pp} | ' + ' | '.join(str(sum(col(r, S_) == s for r in sub)) for s in SC) + f' | {len(sub)} |')

p('\n## 8. 회기 차례별 ② 분포 (참고, 지침 8절 밖)')
cross('회기 × ②', rows, lambda r: col(r, '회기'), [1, 2, 3], lambda r: col(r, S_), SC)

p('\n## 9. 회기 단위 (피드백이 없던 문장)')
wu = wb['회기 단위']
R = [r for r in wu.iter_rows(min_row=3, values_only=True) if r[0]]
blank = [i for i, r in enumerate(R, 1) if r[5] not in ('맞음', '틀림')]
c = collections.Counter((r[2], r[5]) for r in R)
p(f'\n프로그램이 찾은 줄 {len(R)}개, 확인 빈칸 {len(blank)}개{(" " + str(blank)) if blank else ""}')
p('\n| 구분 | 맞음 | 틀림 |'); p('|---|---|---|')
for k in sorted({r[2] for r in R}):
    p(f'| {k} | {c[(k, "맞음")]} | {c[(k, "틀림")]} |')
extra = [r for r in R if r[6] and '가 새 문장' in str(r[6])]
if extra: p(f'\n짝을 바로잡아 새로 드러난 새 문장 {len(extra)}개(메모로 기록): 새 문장 수 = 맞음 {c[("새 문장", "맞음")]} + {len(extra)} = {c[("새 문장", "맞음")] + len(extra)}')
p('바뀜은 짝이 틀린 줄도 바뀐 문장이므로 맞음과 틀림을 모두 센다(나눔, 합침 포함).')
p('\n틀림 줄과 메모:')
for i, r in enumerate(R, 1):
    if r[5] == '틀림': p(f'- {i}줄 {r[0]} {r[1]}회기 {r[2]}: {r[3] or r[4]} / 메모: {r[6] or ""}')

open(out, 'w').write('\n'.join(L) + '\n')
print('\n'.join(L))
