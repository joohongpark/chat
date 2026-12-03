"""3-1 판정표 1차 분류 3판(4판 보완 포함).
2판과 달라진 점
- 문장 나누기: 마침표 뒤에 띄어쓰기 없이 한글이 이어져도 나눈다. 번호만 있는 조각("6.")은 버린다.
- 한 조각에 문장이 둘 이상이면 문장마다 따로 대응한다(지침 규칙: 고칠 곳이 든 문장 기준).
- 대응 점수가 같으면 원문 > 수정안 적용문 > 예시 순, 그다음 위치가 가까운 문장.
- 형태 비교는 자모 단위로 한다(예: 오셨지만/오섰지만).
- 항목 유형(띄어쓰기 항목, 고칠 내용 없음, 겹치는 항목)을 표시한다.
- 예시 표시: Y(대응 문장이 예시와 같음), 따로 덧붙임(대응 문장은 따로 있고 예시가 다른 문장으로 들어감).
- 문장 단위: 수정안을 모두 적용한 초고와 다시 쓴 문장을 비교해 차이를 보여 준다.
- (4판) 지침 2.4에서 대응을 정한 문장 가운데 프로그램 대응과 다른 것(P1 2회기 2, 4문장)은 지침을 따른다. 대응 근거는 '지침 2.4'.
- (4판) 차이가 초고 원문을 그대로 둔 것이면 '(원문 그대로)'라고 표시한다. 모두 원문 그대로이면 세 칸을 '없음'으로 미리 채운다.
"""
import sys, re, difflib, json, datetime, collections
sys.path.insert(0, '.')
from base import *
from align import session_items

SPLIT = re.compile(r'(?<=[.!?。])\s+|\n+|(?<=[가-힣][.!?])(?=[가-힣])')
NUMONLY = re.compile(r'^\d+\.?$')
def sents(t): return [s.strip() for s in SPLIT.split(t or '') if s.strip() and not NUMONLY.match(s.strip())]
def n(s): return re.sub(r'[\s.,!?。~\'"‘’“”:;()]', '', s or '')
def nosp(s): return re.sub(r'\s', '', s or '')
CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'; JUNG = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'
JONG = ['', 'ㄱ', 'ㄲ', 'ㄳ', 'ㄴ', 'ㄵ', 'ㄶ', 'ㄷ', 'ㄹ', 'ㄺ', 'ㄻ', 'ㄼ', 'ㄽ', 'ㄾ', 'ㄿ', 'ㅀ', 'ㅁ', 'ㅂ', 'ㅄ', 'ㅅ', 'ㅆ', 'ㅇ', 'ㅈ', 'ㅊ', 'ㅋ', 'ㅌ', 'ㅍ', 'ㅎ']
def jamo(s):
    out = []
    for ch in s:
        c = ord(ch) - 0xAC00
        if 0 <= c < 11172: out += [CHO[c // 588], JUNG[(c % 588) // 28], JONG[c % 28]]
        else: out.append(ch)
    return ''.join(out)
def sim(a, b): return difflib.SequenceMatcher(None, n(a), n(b)).ratio()
def jwin(target, text):
    """text 안에서 target과 자모 단위로 가장 비슷한 부분의 유사도와 그 부분."""
    t, x = jamo(n(target)), jamo(n(text))
    if not t or not x: return 0.0, ''
    best = (0.0, '')
    L = len(t)
    for w in range(max(1, L - 4), L + 5):
        for i in range(0, max(1, len(x) - w + 1)):
            r = difflib.SequenceMatcher(None, t, x[i:i + w]).ratio()
            if r > best[0]: best = (r, x[i:i + w])
    return best

def align_units(units, R):
    """units: [(src, applied, examples)] → {unit_index: (R_index, score, via)}. 1:1, 순서 강제 없음."""
    cand = []
    for i, (src, applied, exs) in enumerate(units):
        for j, r in enumerate(R):
            s_src, s_app = sim(src, r), sim(applied, r)
            s_ex = max([sim(x, r) for x in exs], default=0)
            score = max(s_src, s_app, s_ex)
            via = '원문' if score == s_src else ('수정안 적용문' if score == s_app else '예시')
            cand.append((round(score, 6), {'원문': 2, '수정안 적용문': 1, '예시': 0}[via], -abs(i - j), i, j, via))
    cand.sort(reverse=True)
    ui, uj, mp = set(), set(), {}
    for score, _p, _d, i, j, via in cand:
        if score < 0.45 or i in ui or j in uj: continue
        mp[i] = (j, score, via); ui.add(i); uj.add(j)
    return mp

def item_type(A, B, others_A, src):
    if A.strip() == B.strip(): return '고칠 내용 없음'
    if nosp(A) == nosp(B): return '띄어쓰기 항목'
    ia = src.find(A)
    for o in others_A:
        io = src.find(o)
        if ia >= 0 and io >= 0 and ia < io + len(o) and io < ia + len(A): return '겹치는 항목'
    return ''

def classify(src, A, B, r, typ, exY, cover_B):
    """② 1차. 반환: (범주, 근거, 확인 표시 목록)"""
    if typ == '고칠 내용 없음':
        return '판정 보류', '고칠 곳과 수정안이 같아 고칠 내용이 없음', ['항목 확인']
    if r is None:
        return '지움', '대응하는 다시 쓴 문장을 찾지 못함(문장을 지웠거나, 일부만 다시 썼거나, 대응 실패)', ['대응 확인']
    if typ == '띄어쓰기 항목':
        rs = re.sub(r'\s+', ' ', r)
        if B in rs: return '수정안대로 고침', '띄어쓰기 항목: 수정안의 띄어쓰기대로 씀', []
        if A in rs: return '고치지 않음', '띄어쓰기 항목: 원래 띄어쓰기가 남음', []
        return '다른 표현으로 고침', '띄어쓰기 항목: 고칠 곳도 수정안도 그대로 있지 않음', ['확인']
    nr = n(r); s_src = sim(src, r)
    flags = []
    if exY: flags.append('예시 확인')
    if n(B) and n(B) in nr:
        if exY and s_src < 0.4 and not cover_B:
            return '문장 교체', f'예시 문장을 옮겼고 초고와 유사도 {s_src:.2f}: 내용이 바뀐 것으로 보임', flags + ['대응 확인']
        if s_src < 0.4: flags.append('대응 확인')
        return '수정안대로 고침', '수정안 표현이 다시 쓴 문장에 있음', flags
    if n(A) and n(A) in nr:
        return '고치지 않음', '고칠 곳 표현이 그대로 남음(띄어쓰기, 문장 부호 무시)', flags
    if s_src < 0.4:
        return '문장 교체', f'초고와 유사도 {s_src:.2f}', flags + ['대응 확인']
    rb, segb = jwin(B, r); ra, sega = jwin(A, r)
    c = jamo(n(core(A, B)))
    if c and segb:
        hit = n(core(A, B)) in nr or (len(c) >= 4 and max(difflib.SequenceMatcher(None, c, segb[i:i + len(c)]).ratio() for i in range(max(1, len(segb) - len(c) + 1))) >= 0.6)
        if (hit and rb >= 0.6) or (rb >= 0.85 and rb > ra and len(jamo(n(B))) >= 6):
            return '수정안대로 고침', f'수정안에서 바뀐 부분({core(A, B)})이 그 자리에 들어감(자모 유사도 {rb:.2f}): 형태가 다르거나 일부만 들어갔는지 확인', flags + ['형태 확인']
    if max(ra, rb) < 0.65:
        return '지움', f'그 자리에 해당하는 표현을 찾지 못함(수정안 {rb:.2f}, 고칠 곳 {ra:.2f})', flags + ['자리 확인']
    return '다른 표현으로 고침', f'고칠 곳이 바뀌었으나 수정안에서 바뀐 부분({core(A, B) or "삭제"})이 들어가지 않음(수정안 {rb:.2f}, 고칠 곳 {ra:.2f})', flags + ['확인']

def strip_tail(A, B, src):
    """수정안이 고칠 곳 바로 뒤의 원문을 다시 담고 있으면(예: '공연도 → 공연을 보러'와 원문의 '보러') 그 부분을 뺀 수정안."""
    i = src.find(A)
    if i < 0: return B
    tail = nosp(src[i + len(A):]); b = nosp(B)
    for k in range(len(b) - 1, 0, -1):
        if tail.startswith(b[k:]) and len(b) - k >= 2:
            return b[:k]
    return B

def core(A, B, src=''):
    """수정안에서 바뀐 부분: 고칠 곳과 수정안을 비교해 수정안 쪽에서 달라진 첫 글자부터 마지막 글자까지."""
    a, b = nosp(A), nosp(strip_tail(A, B, src) if src else B)
    ops = [o for o in difflib.SequenceMatcher(None, a, b).get_opcodes() if o[0] != 'equal']
    if not ops: return ''
    return b[min(o[3] for o in ops):max(o[4] for o in ops)]

def core_units(A, B, src=''):
    """바뀐 부분을 단위별로: [(원문 쪽, 수정안 쪽)]"""
    a, b = nosp(A), nosp(strip_tail(A, B, src) if src else B)
    return [(a[o[1]:o[2]], b[o[3]:o[4]]) for o in difflib.SequenceMatcher(None, a, b).get_opcodes() if o[0] != 'equal']

def wdiff(a, b):
    W = lambda s: re.sub(r'[.,!?。~]', ' ', s or '').split()
    sm = difflib.SequenceMatcher(None, W(a), W(b)); out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != 'equal': out.append((' '.join(W(a)[i1:i2]), ' '.join(W(b)[j1:j2])))
    return out

def eq_idx(x, y):
    """y의 글자 가운데 x와 같은 덩어리에 든 위치"""
    out = set()
    for blk in difflib.SequenceMatcher(None, x, y, autojunk=False).get_matching_blocks():
        out.update(range(blk.b, blk.b + blk.size))
    return out

def sent_diff(src, applied, r):
    """수정안 적용문과 다시 쓴 문장의 차이. 차이마다 '원문 그대로'인지 표시한다(지침 5절).
    원문 그대로: 다시 쓴 쪽 글자가 모두 초고 원문과 같고, 적용문 쪽 글자가 모두 수정안이 새로 넣은 것."""
    W = lambda s: re.sub(r'[.,!?。~]', ' ', s or '').split()
    Wa, Wr = W(applied), W(r)
    An, Rn, Sn = ''.join(map(n, Wa)), ''.join(map(n, Wr)), n(src)
    offA, offR = [0], [0]
    for w in Wa: offA.append(offA[-1] + len(n(w)))
    for w in Wr: offR.append(offR[-1] + len(n(w)))
    eqR, eqA = eq_idx(Sn, Rn), eq_idx(Sn, An)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, Wa, Wr, autojunk=False).get_opcodes():
        if op == 'equal': continue
        x, y = ' '.join(Wa[i1:i2]), ' '.join(Wr[j1:j2])
        if n(x) == n(y): continue  # 띄어쓰기, 문장 부호만 다른 것은 뺀다
        a0, r0 = offA[i1], offR[j1]
        keep = True
        for o, p1, p2, q1, q2 in difflib.SequenceMatcher(None, An[offA[i1]:offA[i2]], Rn[offR[j1]:offR[j2]], autojunk=False).get_opcodes():
            if o == 'equal': continue
            if any(a0 + k in eqA for k in range(p1, p2)) or any(r0 + k not in eqR for k in range(q1, q2)): keep = False
        out.append((x, y, keep))
    return out

# 지침 2.4 '현재 자료에서 대응을 정한 결과' 가운데 프로그램 대응과 다른 것. (참여자, 회기): {초고 문장 순번(0부터): 다시 쓴 문장 순번(0부터)}
# 예: 참여자 1의 2회기에서 초고 2문장과 4문장의 대응을 연구자가 정했다(학습자 문장은 저장소에 싣지 않는다).
GUIDE_ALIGN = {(1, 2): {1: 1, 3: 3}}

if __name__ == '__main__':
    c = conn()
    # 기준 시각: 기본은 10/17 00:00(15명). 추가 완주자는 환경변수 CUTOFF='2026-11-08 00:00'처럼 준다.
    import os
    cut = os.environ.get('CUTOFF')
    cs = completers(c, datetime.datetime.strptime(cut, '%Y-%m-%d %H:%M').replace(tzinfo=KST) if cut else datetime.datetime(2026, 10, 17, 0, 0, tzinfo=KST))
    rows, sent_rows, sess_stats = [], [], []
    for pno, (_, pid, ss) in enumerate(cs, 1):
        for sid, no, topic, _ in ss:
            chunks, rev = session_items(c, sid)
            R = sents(rev)
            units = []  # (chunk_index, src, applied, examples, items)
            for ci, ch in enumerate(chunks):
                p = parse_fb(ch['fb'] or '')
                subs = sents(ch['src']) or [ch['src']]
                if NUMONLY.match((ch['src'] or '').strip()): continue
                a, b, e = p if (p and p[0]) else ({}, {}, {})
                for si, sub in enumerate(subs):
                    its = [k for k in sorted(a) if (a[k] in sub) or (len(subs) == 1) or (si == 0 and not any(a[k] in s for s in subs))]
                    applied = sub
                    for k in its:
                        if a[k] in applied and k in b: applied = applied.replace(a[k], b[k], 1)
                    applied = re.sub(r'(\S+) \1(?=\s|$)', r'\1', applied)
                    units.append(dict(ci=ci, src=sub, chunk_src=ch['src'], applied=applied, exs=[e[k] for k in its if e.get(k)], items=its, a=a, b=b, e=e, nsub=len(subs)))
            mp = align_units([(u['src'], u['applied'], u['exs']) for u in units], R)
            for ci, rj in GUIDE_ALIGN.get((pno, no), {}).items():  # 지침 2.4에서 연구자가 정한 대응
                for ui, u in enumerate(units):
                    if u['ci'] == ci and rj not in {v[0] for v in mp.values()}: mp[ui] = (rj, 1.0, '지침 2.4')
            used = {v[0] for v in mp.values()}
            unmatched_R = [j for j in range(len(R)) if j not in used]
            for ui, u in enumerate(units):
                j = mp.get(ui); r = R[j[0]] if j else None
                via = (j[2] + (' (조각 안 문장)' if u['nsub'] > 1 else '')) if j else '없음'
                if not u['items']:
                    sess_stats.append(dict(P=pno, 회기=no, kind='피드백 없음', src=u['src'], r=r))
                    continue
                exY = bool(r) and any(difflib.SequenceMatcher(None, n(x), n(r)).ratio() >= 0.95 for x in u['exs'])
                appended = [R[jj] for jj in unmatched_R if any(difflib.SequenceMatcher(None, n(x), n(R[jj])).ratio() >= 0.95 for x in u['exs'])]
                other_ex = [x for v in units if v is not u for x in v['exs']]
                exO = bool(r) and not exY and any(difflib.SequenceMatcher(None, n(x), n(r)).ratio() >= 0.95 for x in other_ex)
                ex_mark = 'Y' if exY else ('따로 덧붙임' if appended else ('다른 문장 예시' if exO else ''))
                first = True
                for k in u['items']:
                    A, B, E = u['a'][k], u['b'].get(k, ''), u['e'].get(k, '')
                    typ = item_type(A, B, [u['a'][o] for o in u['items'] if o != k], u['src'])
                    cover_B = bool(r) and len(n(B)) >= 0.8 * len(n(r))
                    cat, why, flags = classify(u['src'], A, B, r, typ, exY, cover_B)
                    if ex_mark in ('따로 덧붙임', '다른 문장 예시'): flags.append('예시 확인')
                    rows.append(dict(P=pno, 회기=no, 주제=topic, 문장번호=u['ci'] + 1, 문장키=f"{pno}-{no}-{u['ci']+1}-{u['src'][:8]}", 첫줄=first,
                                     항목=k, 초고=u['src'], 고칠곳=A, 수정안=B, 예시=E, 다시쓴문장=r or '', 대응근거=via,
                                     항목유형=typ, 바뀐부분='; '.join(f"{x or '∅'}→{y or '∅'}" for x, y in core_units(A, B, u['src'])) or '(없음)', 행동1차=cat, 근거=why, 확인표시=', '.join(dict.fromkeys(flags)), 예시표시=ex_mark,
                                     덧붙인예시=' / '.join(appended)))
                    first = False
                # 문장 단위: 고칠 곳 밖 차이
                if r is None: diff = '(대응 문장 없음)'
                else:
                    d = sent_diff(u['src'], u['applied'], r)
                    diff = '; '.join(f"{x or '∅'} → {y or '∅'}" + (' (원문 그대로)' if k else '') for x, y, k in d) if d else ''
                    if d and all(k for _, _, k in d): diff += ' [모두 원문 그대로]'
                sent_rows.append(dict(문장키=rows[-1]['문장키'], P=pno, 회기=no, 초고=u['src'], 적용문=u['applied'], 다시=r or '', 차이=diff))
            for jj in unmatched_R:
                sess_stats.append(dict(P=pno, 회기=no, kind='새 문장', src='', r=R[jj]))
    sd = {s['문장키']: s for s in sent_rows}
    for row in rows: row['문장차이'] = sd[row['문장키']]['차이'] if row['첫줄'] else ''
    sess_out = []
    for pno, (_, pid, ss) in enumerate(cs, 1):
        for sid, no, topic, _ in ss:
            msgs = c.execute("select kind, learner_text from messages where session_id=? order by id", (sid,)).fetchall()
            d = [m[1] for m in msgs if m[0] == 'draft']; rv = [m[1] for m in msgs if m[0] == 'revision']
            sess_out.append(dict(P=pno, 회기=no, 주제=topic, 초고=d[-1] if d else '', 다시쓴글=rv[-1] if rv else ''))
    json.dump(sess_out, open('sessions_1016.json', 'w'), ensure_ascii=False, indent=1)
    json.dump(rows, open('items_v3.json', 'w'), ensure_ascii=False, indent=1)
    json.dump(dict(sent=sent_rows, sess=sess_stats), open('sent_v3.json', 'w'), ensure_ascii=False, indent=1)
    print(len(rows), '문장', len(sent_rows))
    print(collections.Counter(r['행동1차'] for r in rows))
    print(collections.Counter(r['항목유형'] for r in rows))
    print(collections.Counter(r['예시표시'] for r in rows))
    print('노란 줄', sum(1 for r in rows if r['확인표시']))
    nf = [s for s in sess_stats if s['kind'] == '피드백 없음']
    print('피드백 없는 문장', len(nf), '바뀜', sum(1 for s in nf if s['r'] and n(s['src']) != n(s['r'])), '대응 없음', sum(1 for s in nf if not s['r']),
          '새 문장', sum(1 for s in sess_stats if s['kind'] == '새 문장'))
