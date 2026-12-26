"""Local Feishu group monitor: bounded history or opt-in polling."""
import datetime as dt, json, re
from pathlib import Path
ROOT=Path(__file__).resolve().parent
CONFIG=ROOT/'settings.json'
TZ=dt.timezone(dt.timedelta(hours=8))

def bound(day, clock):
    if clock == '24:00':
        return dt.datetime.combine(day + dt.timedelta(days=1),dt.time(),TZ)
    return dt.datetime.combine(day, dt.time.fromisoformat(clock),TZ)

def schedule(lo, hi, clocks):
    if lo >= hi: return
    a,b=clocks
    day=lo.date()-dt.timedelta(days=1)
    while day<=hi.date():
        left=bound(day,a)
        right=bound(day,b)
        if right==left: raise ValueError('Daily start and end must differ')
        if right<left: right+=dt.timedelta(days=1)
        start=max(left,lo)
        stop=min(right,hi)
        if start<stop: yield start,stop
        day+=dt.timedelta(days=1)

def snapshot():
    if not CONFIG.exists():
        raise ValueError('请复制 settings.example.json 为 settings.json 并填写群与用户 ID')
    cfg=json.loads(CONFIG.read_text(encoding='utf-8-sig'))
    if not re.fullmatch(r'oc_[A-Za-z0-9_-]+',cfg.get('chat_id','')):
        raise ValueError('请填写 chat_id')
    for key in ('download_images','link_notifications'):
        if type(cfg.get(key,False)) is not bool:
            raise ValueError(key+' 必须为布尔值')
    words=cfg.get('keywords',[])
    if not isinstance(words,list) or any(not isinstance(w,str) or not w for w in words):
        raise ValueError('keywords 必须是非空字符串组成的列表')
    return cfg

def windows(cfg, now, poll, previous):
    begin=dt.date.fromisoformat(cfg['start_date']) if cfg.get('start_date') else None
    end=dt.date.fromisoformat(cfg['end_date']) if cfg.get('end_date') else None
    if begin and end and end<begin: raise ValueError('End date precedes start date')
    last=min(now,bound(end,'24:00')) if end else now
    if not poll and not begin and not cfg.get('last_complete_days'):
        raise ValueError('Set start_date or last_complete_days before a history run')
    if begin: first=bound(begin,'00:00')
    elif cfg.get('last_complete_days'):
        n=cfg['last_complete_days']
        if type(n) is not int or not 1<=n<=366: raise ValueError('last_complete_days must be 1 through 366')
        first=bound(now.date()-dt.timedelta(days=n),'00:00')
        if not poll: last=min(last,bound(now.date(),'00:00'))
    else: first=now-dt.timedelta(minutes=15)
    if poll:
        first=max(first,(previous or now)-dt.timedelta(minutes=15))
    return schedule(first,last,cfg.get('daily_window',['00:00','24:00']))

