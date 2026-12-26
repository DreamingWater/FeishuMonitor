"""Feishu local viewer and foreground watcher."""
import argparse, datetime as dt, hashlib, html, json, os, re, sqlite3, subprocess, time
from controller import ROOT, TZ, CONFIG, snapshot, windows, schedule
from client import call, CLI, PROFILE, REQUIRED
from messages import normalize

OUT = ROOT/'reports'
IMAGE = re.compile(r'!\[[^\]\n]*\]\((img_[\w-]+)\)|<img\b[^>]*?key="(img_[\w-]+)"')

def authorize(cfg, mode='history'):
    doc = call(CLI, ['auth','status','--verify','--json'])
    u = doc.get('identities',{}).get('user',{})
    if u.get('status')!='ready' or u.get('verified') is not True:
        raise ValueError('请先登录 feishu-monitor 用户身份')
    required = REQUIRED.copy()
    if not cfg.get('sender_open_ids'):
        required.add('im:chat.members:read')
    if mode=='watch' and cfg.get('link_notifications'):
        required.add('im:chat.user_setting:write')
    missing = required-set((u.get('scope') or '').split())
    if missing:
        raise ValueError('缺少用户权限 '+', '.join(sorted(missing)))

def pages(chat, members, *options):
    args = ['im', '+chat-members-list' if members else '+chat-messages-list',
            '--as','user','--chat-id',chat,'--format','json',*options]
    seen = set()
    cursor = []
    while True:
        result = call(CLI,args+cursor)
        data = result['data']
        items = data['users' if members else 'messages']
        if (result.get('ok') is not True or data.get('truncations') or
            type(data.get('has_more')) is not bool or not isinstance(items,list)):
            raise ValueError('飞书返回数据不完整')
        yield from items
        if not data['has_more']:
            return
        token = data.get('page_token')
        if not token or token in seen:
            raise ValueError('分页异常')
        seen.add(token)
        cursor = ['--page-token',token]
        time.sleep(.2)

def targets(cfg):
    ids = cfg.get('sender_open_ids',[])
    names = cfg.get('sender_names') or ids
    if not isinstance(ids,list) or not isinstance(names,list) or not names or any(
            not isinstance(n,str) or not n.strip() for n in names) or len(set(names))!=len(names):
        raise ValueError('请填写唯一发言人列表')
    if not ids:
        found = {n:set() for n in names}
        for member in pages(cfg['chat_id'], True,'--member-types','user','--page-size','100'):
            if member.get('name') in found:
                found[member['name']].add(member['member_id'])
        for name, matches in found.items():
            print(name, '匹配人数', len(matches))
        if any(len(s)!=1 for s in found.values()):
            raise ValueError('昵称缺失或重名，请核对群成员 ID')
        ids = [next(iter(found[n])) for n in names]
    if not names or len(set(ids))!=len(names) or len(ids)!=len(names) or any(
            not re.fullmatch(r'ou_[\w-]+',i) for i in ids):
        raise ValueError('发言人配置错误')
    if not cfg.get('sender_open_ids'):
        cfg['sender_open_ids'] = ids
        save(CONFIG,json.dumps(cfg,ensure_ascii=False,indent=2))
    return dict(zip(ids,names))

def save(path,content):
    temp = path.with_suffix('.tmp'+str(os.getpid()))
    temp.write_text(content,encoding='utf-8-sig')
    temp.replace(path)

def extract(m,chat,people,a,b,images):
    kind = m.get('msg_type')
    if kind not in ('image','text','post') or (kind=='image' and not images):
        return
    content = m.get('content','')
    if isinstance(content,str) and kind in ('image','post'):
        content = re.sub(r'\[Image: (img_[\w-]+)\]',r'![Image](\1)',content)
    keys = [x or y for x,y in IMAGE.findall(content)] if images and isinstance(content,str) else []
    item = dict(m,msg_type='text',chat_id=m.get('chat_id',chat),content=content)
    if re.fullmatch(r'\d{4}-\d\d-\d\d \d\d:\d\d',str(m['create_time'])):
        item['create_time'] = m['create_time']+':00+08:00'
    if keys or kind=='image':
        item['content'] = '图片占位'
    row = normalize(item,chat,people)
    if not row or not a<=dt.datetime.fromisoformat(row[3])<b:
        return
    if kind=='image' and not keys:
        raise ValueError('未识别的图片格式')
    if keys:
        row = (*row[:4],IMAGE.sub('',content).strip() if kind!='image' else '')
    return (*row,json.dumps(keys))

def read_range(chat,people,a,b,images):
    for m in pages(chat,False,'--start',(a-dt.timedelta(seconds=1)).isoformat(),
                   '--end',b.isoformat(),'--page-size','50','--no-reactions'):
        row = extract(m,chat,people,a,b,images)
        if row:
            yield row

def picture(mid,key):
    folder = OUT/'images'
    folder.mkdir(exist_ok=True)
    stem = hashlib.sha256((mid+key).encode()).hexdigest()
    for ext in ['jpg','png','webp','gif','bmp']:
        dest = folder/f'{stem}.{ext}'
        if dest.exists():
            return dest.relative_to(OUT).as_posix()
    tmp = folder/f'{stem}.{os.getpid()}.part'
    subprocess.run([str(CLI),'im','+messages-resources-download','--as','user',
                    '--profile',PROFILE,'--message-id',mid,'--file-key',key,
                    '--type','image','--output',str(tmp)],cwd=ROOT,
                   capture_output=True,check=True,timeout=45)
    with tmp.open('rb') as f:
        header = f.read(12)
    for magic,ext in [(b'\xff\xd8','jpg'),(b'\x89PNG','png'),(b'RIFF','webp'),(b'GIF8','gif'),(b'BM','bmp')]:
        if header.startswith(magic):
            dest = folder/f'{stem}.{ext}'
            tmp.replace(dest)
            return dest.relative_to(OUT).as_posix()
    raise ValueError('未知图片类型')

def report(rows,people,title,live=False,keywords=()):
    esc = html.escape
    pattern = re.compile('('+'|'.join(map(re.escape,keywords))+')') if keywords else None
    page = ['''<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<style>body{max-width:780px;margin:auto;padding:24px;background:#f4f5f8;color:#182b43;font:16px/1.6 "Microsoft YaHei"}
article{background:white;padding:18px;margin:14px 0;border-radius:12px}p{white-space:pre-wrap;overflow-wrap:anywhere}
img{max-width:100%;max-height:480px}b{color:#00685d}mark{background:#ffdf91}</style>''']
    if live:
        page.append('<meta http-equiv=refresh content=10>')
    page.append(f'<title>{esc(title)}</title><h2>{esc(title)}</h2>{len(rows)} 条 · 北京时间 · 更新于 {dt.datetime.now(TZ):%m-%d %H:%M:%S}')
    lines = [title]
    cards = []
    failed = 0
    for chat,mid,sid,stamp,body,keys in sorted(rows, key=lambda r:(r[3],r[1]),reverse=True):
        heading = f'{stamp[:19].replace("T"," ")}  {people[sid]}'
        lines.append(f'\n{heading} [{mid}]\n{body}')
        cards.append(dict(time=stamp[:16].replace('T',' '),name=people[sid],text=body,pics=[]))
        marked = ''.join(f'<mark>{esc(t)}</mark>' if i%2 else esc(t)
                         for i,t in enumerate(pattern.split(body))) if pattern else esc(body)
        page.append(f'<article><b>{esc(heading)}</b><p>{marked}</p>')
        for key in json.loads(keys):
            try:
                src = picture(mid,key)
                cards[-1]['pics'].append(src)
                page.append(f'<a href="{src}"><img loading=lazy src="{src}"></a>')
                lines.append(src)
            except (OSError,ValueError,subprocess.SubprocessError):
                failed += 1
                cards[-1]['pics'].append(None)
                page.append('图片下载失败')
                lines.append('图片下载失败')
        page.append('</article>')
    path = OUT/('live.html' if live else 'history.html')
    save(path.with_suffix('.txt'),'\n'.join(lines))
    save(path,''.join(page))
    payload = dict(rows=cards,updated=int(time.time()*1000),title=title,keywords=keywords)
    save(path.with_suffix('.js'), 'receive("'+path.stem+'",'+json.dumps(payload)+')')
    print(len(rows),'条，图片失败',failed,path,flush=True)

def run():
    p = argparse.ArgumentParser()
    p.add_argument('mode',choices=['history','watch','bind'])
    p.add_argument('--days',type=int)
    p.add_argument('--hours',nargs=2)
    p.add_argument('--sender')
    p.add_argument('--text',action='store_true')
    args = p.parse_args()
    cfg = snapshot()
    chat = cfg['chat_id']
    if not re.fullmatch(r'oc_[\w-]+',chat):
        p.error('群 ID 无效')
    authorize(cfg,args.mode)
    people = targets(cfg)
    if args.mode=='bind':
        return
    if args.sender:
        people = {i:n for i,n in people.items() if args.sender in (i,n)}
        if not people:
            p.error('发言人未配置')
    images = not args.text and cfg.get('download_images') is True
    live = args.mode=='watch'
    hours = args.hours or (['00:00','24:00'] if live else cfg['daily_window'])
    if live and args.days is not None:
        p.error('--days 仅用于历史查询')
    if args.days is not None:
        cfg.update(last_complete_days=args.days,start_date=None,end_date=None)
    OUT.mkdir(exist_ok=True)
    db = sqlite3.connect(ROOT/'messages.sqlite3',timeout=30)
    db.execute('CREATE TABLE IF NOT EXISTS archive(chat,id,sender,stamp,body,images,PRIMARY KEY(chat,id))')
    delay = cfg.get('poll_seconds',15)
    if not 5<=delay<=3600:
        p.error('轮询间隔必须为 5 到 3600 秒')
    previous = dt.datetime.now(TZ).replace(microsecond=0,second=0)-dt.timedelta(hours=2)
    shown = {}
    checked = time.monotonic()
    if live and os.name=='nt':
        import msvcrt
        watch_lock=(ROOT/'watch.lock').open('a+b')
        try:
            msvcrt.locking(watch_lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            p.error('监测已经在运行')
        (ROOT/'watch.pid').write_text(str(os.getpid()),encoding='ascii')
    linked = live and cfg.get('link_notifications') is True and hours==['00:00','24:00']
    if linked:
        import notify_guard as guard
        worker,beat=guard.launch(delay,chat)
    if live and cfg.get('link_notifications') and not linked:
        p.error('通知联动仅支持全天监测')
    initial=True
    while True:
        now = dt.datetime.now(TZ).replace(microsecond=0)
        ranges = list(schedule(previous,now,hours) if live else windows(cfg,now,False,None))
        try:
            if time.monotonic()-checked>600:
                authorize(cfg,args.mode)
                checked = time.monotonic()
            rows = {r[1]:r for a,b in ranges for r in read_range(chat,people,a,b,images)}
            with db:
                for row in rows.values():
                    db.execute('''INSERT INTO archive VALUES(?,?,?,?,?,?)
                        ON CONFLICT(chat,id) DO UPDATE SET body=excluded.body,
                        images=CASE WHEN ? THEN excluded.images ELSE archive.images END''',(*row,images))
            if live:
                if live and os.name=="nt" and not initial and any(mid not in shown and r[3][:16]>=previous.isoformat()[:16] for mid,r in rows.items()):
                    import winsound
                    winsound.MessageBeep()
                for mid,r in rows.items():
                    if shown.get(mid)!=r:
                        print(r[3],people[r[2]],r[4] or '[图片]',flush=True)
                shown.update(rows)
                previous = now.replace(second=0)-dt.timedelta(seconds=60)
            else:
                shown = rows
            title = ('实时监测' if live else (f'{ranges[0][0]:%Y-%m-%d} 至 {(ranges[-1][1]-dt.timedelta(seconds=1)):%Y-%m-%d}' if ranges else '无可查时段'))
            report(list(shown.values()),people,cfg.get('chat_name','飞书群')+' · '+title+' · '+'–'.join(hours)+' · '+' / '.join(people.values()),live,cfg.get('keywords',[]))
            initial=False
            if linked:
                if worker.poll() is not None:
                    worker,beat=guard.launch(delay,chat)
                beat.touch()
            if not live:
                return
        except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
            if not live:
                raise
            print('查询失败，稍后补查',type(exc).__name__,flush=True)
        time.sleep(delay)

if __name__=='__main__':
    try:
        run()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc))
    except KeyboardInterrupt:
        print('已停止')
