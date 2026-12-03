import os, sqlite3, re, datetime, json
# 실험 플랫폼의 응답 DB(읽기 전용으로 연다). 저장소에는 포함하지 않는다.
DB='file:' + os.environ.get('STUDY_DB', '../study-platform/backend/study.db') + '?mode=ro'
KST=datetime.timezone(datetime.timedelta(hours=9))
def conn(): return sqlite3.connect(DB, uri=True)
def completers(c, cutoff):
    ts=cutoff.timestamp()
    out=[]
    for pid, inel, wd in c.execute('select id, ineligible, withdrawn from participants'):
        if inel or wd: continue
        kinds={k:t for k,t in c.execute('select kind, submitted_at from surveys where participant_id=?',(pid,))}
        post=[t for k,t in kinds.items() if 'post' in k]
        if not post or min(post)>ts: continue
        ss=c.execute("select id, session_no, topic_id, completed_at from sessions where participant_id=? and completed_at is not null and completed_at<=? order by session_no",(pid,ts)).fetchall()
        if len(ss)>=3: out.append((min(post),pid,ss))
    out.sort()
    return out
ITEM=re.compile(r'\[(\d+)\]\s*(.+)')
def parse_fb(text):
    if '고칠 곳이 없습니다' in text: return None
    m1=re.search(r'고칠 곳\s*\n(.*?)\n\s*2\)',text,re.S)
    m2=re.search(r'이렇게 써요\s*\n(.*?)\n\s*3\)',text,re.S)
    m3=re.search(r'예시\s*\n(.*?)\n\s*4\)',text,re.S)
    g=lambda m: {int(a):b.strip() for a,b in ITEM.findall(m.group(1))} if m else {}
    return g(m1), g(m2), g(m3)
