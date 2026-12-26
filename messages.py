import datetime as dt, json, re
from controller import TZ
MEDIA = re.compile(r'!\[[^\]\n]*\]\((?:img_|file_)[^)\n]*\)|<(?:img|file|audio|video|media|folder|sticker)\b[^>]*?/>', re.I)

def normalize(m, chat, people):
    if m.get('chat_id') != chat or m.get('deleted') or m.get('msg_type') not in ('text','post'):
        return None
    sender = m.get('sender')
    if not isinstance(sender, dict):
        raise ValueError('Missing sender object on scoped text')
    sid = sender.get('open_id') or sender.get('id')
    if isinstance(sid, dict): sid = sid.get('open_id')
    if not sid: raise ValueError('Missing sender ID on scoped text')
    if sid not in people: return None
    body = m.get('content')
    if isinstance(body, dict): body = body.get('text')
    if not isinstance(body, str): raise ValueError('Unexpected text format')
    if body.startswith('{'):
        try:
            parsed = json.loads(body)
            if isinstance(parsed, dict) and isinstance(parsed.get('text'), str): body = parsed['text']
        except json.JSONDecodeError:
            pass
    body = MEDIA.sub('',body).strip()
    if not body: return None
    stamp = str(m['create_time'])
    if stamp.isdigit():
        n = int(stamp)
        stamp = dt.datetime.fromtimestamp(n / (1000 if n >= 100_000_000_000 else 1), TZ).isoformat()
    else:
        date = dt.datetime.fromisoformat(stamp.replace('Z','+00:00'))
        if date.tzinfo is None: raise ValueError('Timestamp without timezone')
        stamp = date.astimezone(TZ).isoformat()
    return (chat, m['message_id'], sid, stamp, body)

