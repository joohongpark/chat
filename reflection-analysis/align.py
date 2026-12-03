import sys, re, difflib
sys.path.insert(0, '.')
from base import *
SPLIT=re.compile(r'(?<=[.!?。])\s+|\n+')
def sents(t): return [s.strip() for s in SPLIT.split(t or '') if s.strip()]
def norm(s): return re.sub(r'[\s.,!?。~]','',s)
def align(chunks, rev):
    """원 문장 목록과 다시 쓴 문장 목록을 순서를 지키며 대응(difflib 기반 DP)."""
    R=sents(rev); n,m=len(chunks),len(R)
    sim=[[difflib.SequenceMatcher(None,norm(a),norm(b)).ratio() for b in R] for a in chunks]
    # DP: 각 원 문장은 다시 쓴 문장 하나에 대응하거나 없음(삭제). 순서 보존.
    best=[[0.0]*(m+1) for _ in range(n+1)]; bk=[[None]*(m+1) for _ in range(n+1)]
    for i in range(n+1):
        for j in range(m+1):
            if i==0 and j==0: continue
            cands=[]
            if i>0: cands.append((best[i-1][j],('del',i-1)))
            if j>0: cands.append((best[i][j-1],('ins',j-1)))
            if i>0 and j>0 and sim[i-1][j-1]>=0.35: cands.append((best[i-1][j-1]+sim[i-1][j-1],('match',i-1,j-1)))
            best[i][j],bk[i][j]=max(cands,key=lambda x:x[0])
    i,j=n,m; mp={}
    while i>0 or j>0:
        b=bk[i][j]
        if b[0]=='match': mp[b[1]]=(R[b[2]],sim[b[1]][b[2]]); i-=1; j-=1
        elif b[0]=='del': i-=1
        else: j-=1
    return mp, R
def session_items(c, sid):
    chunks=[]; 
    msgs=c.execute("select role,kind,learner_text,text from messages where session_id=? order by id",(sid,)).fetchall()
    rev=[m for m in msgs if m[1]=='revision']
    rev=rev[-1][2] if rev else None
    cur=None
    for role,kind,lt,tx in msgs:
        if kind=='chunk': cur={'src':lt,'fb':None}; chunks.append(cur)
        elif kind=='feedback' and cur is not None: cur['fb']=tx
    return chunks, rev
