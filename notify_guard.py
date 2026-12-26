"""Independent Windows watchdog for one Feishu chat."""
import re, json, msvcrt, os, subprocess, sys, time
from pathlib import Path
import psutil
from client import call, CLI

ROOT = Path(__file__).resolve().parent
CHAT = None
PENDING = ROOT/'restore-notifications.pending'

def request(method, body):
    result = call(CLI,
                  ['im','chat.user_setting',method,'--as','user','--data',json.dumps(body)])
    if not result.get('ok') or result['data'].get('invalid_ids'):
        raise ValueError('Notification request failed')
    return result['data']

def muted():
    item, = request('batch_query',{'chat_ids':[CHAT]})['items']
    if item['chat_id']!=CHAT or type(item['is_muted']) is not bool:
        raise ValueError('Unexpected preference')
    return item['is_muted']

def change(value):
    request('batch_update',{'chat_settings':[{'chat_id':CHAT,'is_muted':value}]})
    if muted()!=value:
        raise ValueError('Preference not confirmed')

def log(message):
    with (ROOT/'notifications.log').open('a',encoding='utf8') as f:
        print(time.strftime('%Y-%m-%d %H:%M:%S'),message,file=f)

def restore():
    global CHAT
    while PENDING.exists():
        try:
            CHAT=PENDING.read_text().strip()
            if not re.fullmatch(r'oc_[A-Za-z0-9_-]+',CHAT):
                raise ValueError('恢复记录无效')
            change(False)
            PENDING.unlink()
            log('通知已恢复并验证')
        except Exception as exc:
            log('恢复重试 '+type(exc).__name__)
            time.sleep(10)

def supervise(pid,started,timeout,chat=None):
    global CHAT
    with (ROOT/'notify.lock').open('a+b') as lock:
        msvcrt.locking(lock.fileno(),msvcrt.LK_LOCK,1)
        restore()
        if not pid:
            return
        CHAT=chat
        proc=psutil.Process(pid)
        if proc.create_time()!=started:
            return
        beat=ROOT/f'watch-{pid}.beat'
        log(f'守护启动 {pid}')
        try:
            while proc.is_running():
                fresh=beat.exists() and time.time()-beat.stat().st_mtime<timeout
                if fresh and not PENDING.exists():
                    try:
                        muted()
                        PENDING.write_text(CHAT)
                        change(True)
                        log('普通消息免打扰已验证')
                    except Exception as exc:
                        log('联动失败 '+type(exc).__name__)
                        restore()
                        time.sleep(5)
                elif not fresh:
                    restore()
                time.sleep(1)
        finally:
            restore()
            beat.unlink(missing_ok=True)

def launch(delay,chat):
    proc=psutil.Process()
    beat=ROOT/f'watch-{proc.pid}.beat'
    beat.unlink(missing_ok=True)
    guard=subprocess.Popen([sys.executable,'-B',str(ROOT/'notify_guard.py'),
                            str(proc.pid),str(proc.create_time()),str(max(75,delay*3)),chat],
                           cwd=ROOT,creationflags=subprocess.DETACHED_PROCESS|subprocess.CREATE_NEW_PROCESS_GROUP,
                           stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    return guard,beat

if __name__=='__main__':
    if sys.argv[1:]==['recover']:
        supervise(0,0,0)
    else:
        supervise(int(sys.argv[1]),float(sys.argv[2]),int(sys.argv[3]),sys.argv[4])
