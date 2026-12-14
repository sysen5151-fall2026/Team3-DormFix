"""Equipment cards, self-service sessions and resident-confirmed handoff records."""
import hashlib
import json
import re
import time
from urllib.parse import urlsplit

import ticket_store
from resident_guide import answer, SOURCES

TOPICS = {'disposal':'Garbage disposal','dishwasher':'Dishwasher','thermostat':'Thermostat','wifi':'Wi-Fi'}
GUIDE_TOPICS = frozenset(TOPICS)
TOPICS.update(fridge='Refrigerator', fan='Exhaust fan', lamp='Ceiling light')
PROFILES = {'standard':'General guide / verify with the resident','manual':'InSinkErator · external reset (non-EZ)','ez':'InSinkErator EZ Connect · wall switch','reference':'Manual only / other configuration'}
CHECKS = {
    'label':('Checked the exterior model label or manual','查看了机身外部铭牌或说明书'),
    'reset_once':('Gently pressed the identified external reset once','按本机说明书轻按了一次外置复位键'),
    'cool_down':('Waited with the wall switch off as instructed','按指引关闭墙壁开关并等待冷却'),
    'door':('Checked for a blocked door and closed it normally','检查洗碗机门是否被挡住并正常关门'),
    'panel':('Checked the lock or delay indicator','检查童锁或延时启动指示灯'),
    'mode':('Checked thermostat mode and target temperature','检查温控器模式和目标温度'),
    'wireless':('Checked Wi-Fi and airplane mode on my device','检查自己设备的 Wi-Fi 和飞行模式'),
    'reconnect':('Tried reconnecting to the residence network','尝试重新连接宿舍网络')}
OUTCOMES={'unchanged':('Issue persists','问题仍在'),'improved':('Partly improved','有所改善'),'stopped':('Stopped before finishing','中途停止')}
OFFERED={'manual':['reset_once'],'ez':['cool_down'],'screen':['label'],'model':['label'],
         'dishwasher':['door','panel'],'thermostat':['mode'],'wifi':['wireless','reconnect']}
SEEDS=[
 ('DFX-101','disposal','InSinkErator','Classroom sample A · external-reset configuration',SOURCES['disposal'][1],'manual'),
 ('DFX-102','disposal','InSinkErator','Classroom sample B · EZ Connect wall switch',SOURCES['disposal'][1],'ez')]
def install(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS guide_assets(
      code TEXT PRIMARY KEY, topic TEXT NOT NULL, brand TEXT NOT NULL, model TEXT NOT NULL,
      manual TEXT NOT NULL, profile TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS guide_sessions(
      sid TEXT PRIMARY KEY, actor TEXT NOT NULL REFERENCES accounts(account_id), asset TEXT NOT NULL,
      started REAL NOT NULL, touched REAL NOT NULL, outcome TEXT NOT NULL, draft_at REAL,
      ticket_id TEXT UNIQUE REFERENCES tickets(ticket_id), token TEXT NOT NULL DEFAULT '',
      last_request TEXT NOT NULL DEFAULT '', reply TEXT NOT NULL DEFAULT '{}',
      offered TEXT NOT NULL DEFAULT '[]', checks TEXT NOT NULL DEFAULT '{}');
    CREATE INDEX IF NOT EXISTS guide_by_outcome ON guide_sessions(outcome,touched);""")
    c.executemany('INSERT OR IGNORE INTO guide_assets VALUES(?,?,?,?,?,?)',SEEDS)

def asset_values(form):
    values=[str(form.get(k,'')).strip() for k in ('code','topic','brand','model','manual','profile')]
    code,topic,brand,model,manual,profile=values
    code=code.upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9-]{2,31}',code):raise ValueError('Use a 3–32 character equipment code with letters, numbers or hyphens.')
    if topic not in TOPICS or profile not in PROFILES or not 0<len(brand)<=65 or not 0<len(model)<=110:raise ValueError('Check the equipment type, brand, model and guide selection.')
    u=urlsplit(manual)
    if (manual or profile in ('manual','ez')) and (u.scheme!='https' or not u.hostname or u.username or u.password or len(manual)>400 or any(x.isspace() for x in manual)):raise ValueError('Enter an HTTPS link to the manufacturer manual.')
    if topic not in GUIDE_TOPICS:profile='reference'
    if profile in ('manual','ez') and (topic!='disposal' or brand.casefold()!='insinkerator' or form.get('verified')!='yes'):
        raise ValueError('Verify the InSinkErator model, switch type and manual before selecting this reset guide.')
    return (code,topic,brand,model,manual,profile)

def save_asset(form):
    import spatial
    vals=asset_values(form)
    with ticket_store.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        installed=c.execute('SELECT * FROM home_assets WHERE code=?',(vals[0],)).fetchone()
        if installed and vals[1]!=installed['kind']:
            raise ValueError('This installed equipment code is tied to its equipment type.')
        placement=form.get('placement','')
        if placement:
            if placement not in spatial.installation_rooms() or vals[1] not in spatial.EQUIPMENT:
                raise ValueError('Choose a listed room and a supported equipment type.')
            unit,level,area=placement.split('|')
            if installed and (unit,int(level),area)!=(installed['unit'],installed['level'],installed['area']):
                raise ValueError('This code already belongs to equipment in a different room.')
        if form.get('edit_code'):
            if form['edit_code']!=vals[0]:raise ValueError('The printed equipment code must stay with this device.')
            if not c.execute('UPDATE guide_assets SET topic=?,brand=?,model=?,manual=?,profile=? WHERE code=?',(*vals[1:],vals[0])).rowcount:raise ValueError('Unknown equipment code.')
        else:
            if not c.execute('INSERT OR IGNORE INTO guide_assets VALUES(?,?,?,?,?,?)',vals).rowcount:raise ValueError('Equipment code already exists. Use Edit to update the registered device.')
        if placement and not installed:
            c.execute('INSERT INTO home_assets VALUES(?,?,?,?,?)',(vals[0],unit,int(level),area,vals[1]))
    return vals[0]

def find_asset(code):
    if not isinstance(code,str):raise ValueError('equipment')
    with ticket_store.connect() as c:
        row=c.execute('SELECT * FROM guide_assets WHERE code=?',(code.strip().upper(),)).fetchone()
        if not row:raise ValueError('Unknown equipment code')
        return dict(row)

def assets():
    with ticket_store.connect() as c:
        return [dict(r) for r in c.execute('SELECT a.*,p.unit,p.level,p.area FROM guide_assets a LEFT JOIN home_assets p USING(code) ORDER BY a.code')]

def owned(row,actor):
    if not row or row['actor']!=actor:raise PermissionError('This consultation is unavailable for this resident.')
    return row

def handoff(row):
    return {'device':json.loads(row['asset']), 'steps':[{'id':k,'label':CHECKS[k]} for k in json.loads(row['offered'])]}

def turn(actor,data):
    sid=data['sid']
    if not isinstance(sid,str) or not re.fullmatch(r'[a-f0-9]{32}',sid):raise ValueError('session')
    token=data.get('state','')
    signature=hashlib.sha256(json.dumps([token,data.get('choice',''),data.get('text',''),data.get('lang','en'),data.get('device','')],ensure_ascii=False).encode()).hexdigest()
    with ticket_store.connect() as c:
        row=c.execute('SELECT * FROM guide_sessions WHERE sid=?',(sid,)).fetchone()
    if row:
        owned(row,actor)
        if row['last_request']==signature and row['outcome'] in ('open','urgent','resolved') and (row['outcome']!='resolved' or json.loads(row['reply']).get('stage')=='resolved'):return json.loads(row['reply'])
        if row['outcome']!='open' or row['token']!=token:raise ValueError('state')
        device=json.loads(row['asset'])
    else:
        if token:raise ValueError('state')
        device=find_asset(data['device']) if data.get('device') else None
    result=answer(actor,token,data.get('text',''),data.get('choice',''),data.get('lang','en'),device=device)
    offered=list(dict.fromkeys((json.loads(row['offered']) if row else [])+OFFERED.get(result.pop('node'),[])))
    outcome=result['stage'] if result['stage'] in ('urgent','resolved') else 'open'
    now=time.time()
    with ticket_store.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=c.execute('SELECT * FROM guide_sessions WHERE sid=?',(sid,)).fetchone()
        if current:
            owned(current,actor)
            if current['last_request']==signature and current['outcome']==outcome:return json.loads(current['reply'])
            if current['token']!=token or current['outcome']!='open':raise ValueError('state')
        else:
            c.execute('INSERT INTO guide_sessions(sid,actor,asset,started,touched,outcome) VALUES(?,?,?,?,?,?)',
                      (sid,actor,json.dumps(device),now,now,'open'))
        c.execute('UPDATE guide_sessions SET touched=?,outcome=?,token=?,last_request=?,reply=?,offered=? WHERE sid=?',
                  (now,outcome,result['state'],signature,json.dumps(result),json.dumps(offered),sid))
    return result

def disposition(actor,sid,action):
    if not isinstance(sid,str):raise ValueError('session')
    now=time.time()
    with ticket_store.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        row=owned(c.execute('SELECT * FROM guide_sessions WHERE sid=?',(sid,)).fetchone(),actor)
        old=row['outcome']
        if action=='abandoned':
            if old=='open':c.execute("UPDATE guide_sessions SET outcome='abandoned',touched=? WHERE sid=?",(now,sid))
            return {'ok':True}
        if action not in ('draft','resolved'):raise ValueError('action')
        if old==action:return handoff(row)
        if old!='open' or (action=='resolved' and json.loads(row['reply']).get('stage')!='result'):
            raise ValueError('This conversation has already ended or cannot be marked fixed.')
        c.execute('UPDATE guide_sessions SET outcome=?,touched=?,draft_at=CASE WHEN ?=\'draft\' THEN ? ELSE draft_at END WHERE sid=?',(action,now,action,now,sid))
        return handoff(row)

def draft_info(actor,sid,submission_key=''):
    with ticket_store.connect() as c:
        row=owned(c.execute('SELECT * FROM guide_sessions WHERE sid=?',(sid,)).fetchone(),actor)
        if row['outcome']!='draft':
            same_ticket=row['outcome']=='submitted' and submission_key and c.execute(
                'SELECT 1 FROM tickets WHERE ticket_id=? AND resident_id=? AND submission_key=?',
                (row['ticket_id'],actor,submission_key)).fetchone()
            if not same_ticket:raise ValueError('This draft is no longer active.')
        return handoff(row)

def link_ticket(c,actor,guide,ticket_id):
    sid,checks=guide
    row=owned(c.execute('SELECT * FROM guide_sessions WHERE sid=?',(sid,)).fetchone(),actor)
    if row['outcome']!='draft':raise ValueError('This consultation is no longer an open draft.')
    allowed=json.loads(row['offered'])
    other=checks.get('other')
    if other is not None and (not isinstance(other,dict) or not 0<len(other.get('text',''))<=160 or other.get('outcome') not in OUTCOMES):
        raise ValueError('For an additional check, enter what you actually did and select its result, or clear both fields.')
    if any(k not in allowed or v not in OUTCOMES for k,v in checks.items() if k!='other'):raise ValueError('Review the attempted checks and their results.')
    c.execute("UPDATE guide_sessions SET outcome='submitted',ticket_id=?,checks=?,touched=? WHERE sid=?",
              (ticket_id,json.dumps(checks),time.time(),sid))

def ticket_note(ticket_id):
    with ticket_store.connect() as c:
        row=c.execute('SELECT asset,checks FROM guide_sessions WHERE ticket_id=?',(ticket_id,)).fetchone()
    if row:return json.loads(row['asset']),json.loads(row['checks'])
    return None

def metrics():
    with ticket_store.connect() as c:
        rows=c.execute("""SELECT CASE WHEN outcome='open' AND touched<? THEN 'abandoned' ELSE outcome END AS bucket,
                          COUNT(*) AS n,COUNT(draft_at) AS prepared FROM guide_sessions GROUP BY bucket""",(time.time()-1800,)).fetchall()
    counts={k:0 for k in ('open','abandoned','resolved','draft','submitted','urgent')}
    counts.update({r['bucket']:r['n'] for r in rows})
    return dict(counts,total=sum(counts.values()),prepared=sum(r['prepared'] for r in rows))

