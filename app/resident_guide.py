"""Resident-only retrieval assistant. Advice is selected from bilingual manufacturer guides."""
from collections import Counter
import hashlib
import hmac
import http.client
import json
import math
import os
import re
import secrets
import time
import unicodedata
from base64 import urlsafe_b64decode, urlsafe_b64encode

RESET = 'https://www.insinkerator.com/en-us/support/resetting-a-garbage-disposal'
JAM = 'https://www.insinkerator.com/en-us/support/fixing-a-jammed-garbage-disposal'
GAS = 'https://www.nyseg.com/web/nyseg/safety/naturalgassafety/gasleaks'
SOURCES = {
    'disposal': ('InSinkErator', RESET),
    'dishwasher': ('Whirlpool', 'https://producthelp.whirlpool.com/Dishwashers/Dishwasher/Operation/Not_Starting%2F%2FNo_Operation/Not_Starting_or_Operating_-_Dishwasher'),
    'thermostat': ('Google Nest', 'https://support.google.com/googlehome/answer/9243193'),
    'wifi': ('Microsoft Support', 'https://support.microsoft.com/en-us/windows/experience/connectivity-networking/fix-wi-fi-connection-issues-in-windows')
}
EXAMPLES = {
    'disposal': ['garbage disposal','garbage disposer','food waste grinder under the kitchen sink','my sink disposal will not turn on','sink garbage grinder','food shredder in my sink','insinkerator badger','厨房垃圾处理器','厨房粉碎机坏了','厨房粉碎机','食物粉碎器','垃圾粉碎机','水槽粉碎机','厨余研磨机','洗碗池下面的碎渣机','廚餘處理機','厨余垃圾粉碎机'],
    'dishwasher': ['dishwasher will not start','dish washer is not running','dishwashing machine','my dishes wash cycle will not begin','洗碗机打不开','洗碗機','洗碗机没有启动','洗碗机按开始没反应'],
    'thermostat': ['room thermostat','adjust heating temperature','my room is cold heat is off','my room is not heating','nest temperature setting','房间太冷','暖气不热','暖氣','室温设定','温控器','空调温度'],
    'wifi': ['wifi','wi-fi','wireless network','my laptop cannot connect to the dorm internet','my dorm wifi keeps disconnecting','宿舍无线网','电脑不能上网','无线网络','连不上网','宿舍没网']
}
def tokens(text):
    words=re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+',text.lower())
    stop={'this','that','the','is','are','in','of','my','on','i','a','to','it','for','not','won','t','can','cannot','does','work','broken','stopped','and','will','with','room'}
    words=[w for w in words if w not in stop]
    parts=[]
    for w in words:
        parts.append('w:'+w)
        for n in (2,3):
            parts.extend(w[i:i+n] for i in range(len(w)-n+1))
    return Counter(parts)
_DOCS=[(k,tokens(text)) for k,examples in EXAMPLES.items() for text in examples]
_DF=Counter(term for _,v in _DOCS for term in v)
def vector(counts):
    weighted={t:min(c,2)*(1+math.log((len(_DOCS)+1)/(_DF.get(t,0)+1))) for t,c in counts.items()}
    norm=math.sqrt(sum(a*a for a in weighted.values())) or 1
    return {t:v/norm for t,v in weighted.items()}
_INDEX=[(k,vector(v)) for k,v in _DOCS]
_OTHER=['my bedroom closet door fell off','broken window','bed frame mattress chair lock door','我的床架断了','柜门坏了','门锁窗户破了','灯泡不亮','the curtain fell down','ceiling fan makes noise']
_INDEX.extend(('unknown',vector(tokens(q))) for q in _OTHER)
def closest(text):
    v=vector(tokens(text)); scores={k:0.0 for k in (*EXAMPLES,'unknown')}
    for k,example in _INDEX:
        scores[k]=max(scores[k],sum(v.get(f,0)*w for f,w in example.items()))
    (a,x),(_,y),*_=sorted(scores.items(),key=lambda p:-p[1])
    return a if a in EXAMPLES and x>=.26 and x-y>=.075 else None

def local_model_topic(text):
    model=os.getenv('DORMFIX_GUIDE_OLLAMA_MODEL','').strip()
    if not model or 'cloud' in model.lower():return None
    # Only a topic label can reach the decision tree. The URL and choices are fixed.
    conn=http.client.HTTPConnection('127.0.0.1',11434,timeout=3)
    try:
        allowed=list(EXAMPLES)+['unknown']
        payload={'model':model,'stream':False,'format':'json','options':{'temperature':0,'num_predict':35},
                 'messages':[{'role':'system','content':'Identify the device explicitly discussed. Return a JSON object with only topic, one of '+', '.join(allowed)+'. Use unknown for uncertainty or other devices. Never generate instructions.'},
                             {'role':'user','content':text}]}
        conn.request('POST','/api/chat',json.dumps(payload).encode(),{'Content-Type':'application/json'})
        res=conn.getresponse()
        if res.status!=200:return None
        label=json.loads(json.loads(res.read(16384))['message']['content'])['topic']
        return label if isinstance(label,str) and label in EXAMPLES else None
    except (OSError,http.client.HTTPException,ValueError,TypeError,KeyError):
        return None
    finally:conn.close()

# Each continuation is issued by this process for one active demo resident. No messages enter SQLite.
_SECRET=secrets.token_bytes(32)
def pack(actor,stage,topic):
    raw=json.dumps([actor,stage,topic,time.time()],separators=(',',':')).encode()
    return urlsafe_b64encode(raw+hmac.digest(_SECRET,raw,'sha256')).decode()
def unpack(actor,token):
    if not token:return 'start',''
    if not isinstance(token,str) or len(token)>700:raise ValueError('state')
    try:
        data=urlsafe_b64decode(token); raw,mac=data[:-32],data[-32:]
        if not hmac.compare_digest(mac,hmac.digest(_SECRET,raw,'sha256')):raise ValueError('state')
        who,stage,topic,stamp=json.loads(raw)
        if who!=actor or not 0<=time.time()-stamp<7200:raise ValueError('state')
        return stage,topic
    except (ValueError,TypeError,UnicodeError) as exc:raise ValueError('state') from exc

LABELS={
    'disposal':('Garbage disposal','厨房垃圾处理器'),'dishwasher':('Dishwasher','洗碗机'),
    'thermostat':('Thermostat','温控器'),'wifi':('Wi-Fi','无线网络'),
    'silent':('Silent and dry; no warning signs','完全无声、干燥，无异常迹象'),
    'hum':('Humming, stuck or leaking','嗡响、卡住或漏水'),
    'unsure':('I’m not sure','我不确定'),
    'manual':('My manual confirms an external red reset','说明书确认是外置红色复位键'),
    'ez':('EZ Connect with a wall switch','EZ Connect 墙壁开关型'),
    'other':('Other model or unknown','其他型号或不确定'),
    'failed':('Still not working','仍未解决'),
    'yes':('Yes, that’s the device','对，就是这个设备'),
    'different':('Choose another device','选择其他设备')
}
MESSAGES={
  'resolved':('Glad it is working again. No ticket has been created.','问题已解决，本次排查没有创建工单。'),
  'reference':('Use the matching manual linked on this equipment card. This unit has no verified self-service procedure in DormFix. If it remains faulty, prepare a request for maintenance.','请查看设备卡上的本机说明书。DormFix 尚未为这台设备登记已核实的自助步骤；如果故障持续，可准备物业报修草稿。'),
  'unknown':('Which device is giving you trouble? Choose one below. For another problem, you can prepare a maintenance request.','是哪个设备出了问题？可以从下方选择。其他问题也可以直接准备报修草稿。'),
  'confirm':('Did I identify the right device?','我判断的是下面这个设备，对吗？'),
  'screen':('Leave the disposal switched off. Keep hands and tools out of the drain. Thinking about the last time you tried it, was it completely silent and dry, with no smell, smoke, sparks, jam or repeated tripping? You don’t need to run it to answer.','先保持垃圾处理器关闭，手和工具都不要伸进排水口。回想上次使用时，它是否完全无声、周围干燥，而且没有异味、冒烟、火花、卡住或反复跳停？不用开机验证。'),
  'model':('Which model matches your own InSinkErator manual or label? Choose the red-button option only for a non-EZ Connect unit whose manual identifies an external reset button. If you cannot identify it without moving equipment, choose Other.','请按铭牌或你这台 InSinkErator 的说明书选择。只有非 EZ Connect 型号、且说明书明确标出外置红色复位键，才选第一项。若要挪动设备才能确认，请选“其他型号或不确定”。'),
  'manual':('With the wall switch OFF, look only at the dry exterior underneath the unit. If the identified red overload button is protruding and safely reachable, gently press it once and release. If it is flush, will not stay in, or the unit trips again, stop and contact maintenance. Keep hands out of the opening. Use your manual for the normal restart.','保持墙壁开关关闭，只看机器干燥的外侧底部。如果说明书标出的红色过载复位键已经弹出，并且能安全触及，轻按一次就松手，不用长按。如果按钮没有弹出、按下后弹回或机器再次跳停，请停用并联系物业。不要把手伸进排水口。正常启动按本机说明书进行。'),
  'ez':('Wall-switch EZ Connect models reset automatically. Keep the wall switch off and allow up to 20 minutes for cooling. Follow the model manual for normal use afterward. If it stays silent or trips again, leave it off and ask maintenance.','墙壁开关型 EZ Connect 会自动复位。保持墙壁开关关闭，等机器冷却，厂家给出的时间最长约 20 分钟。之后按本机说明书正常使用；若仍无反应或再次跳停，请停用并联系物业。'),
  'modelstop':('Keep the disposal off. Without a matching manual I can’t identify a reset control. Maintenance can identify the unit and inspect it.','请保持关闭。型号和说明书没有确认，无法可靠判断哪个是复位键；可请物业识别型号并检查。'),
  'service':('Stop using the affected appliance and leave it as it is for maintenance. Avoid touching wet equipment, opening panels or reaching into the drain. You can carry your observations into a draft below.','请停用有问题的设备，留给物业检查。不要触碰潮湿的设备、拆面板或伸手进排水口。可以把观察到的情况带入下方的报修草稿。'),
  'urgent':('Stop troubleshooting. Move away to safety. If there may be gas, do not use switches or appliances. For immediate danger, call 911 in the U.S. from a safe location and use your building’s emergency channel. This chat does not alert anyone.','请停止排查，先到安全处。若可能有燃气泄漏，不要操作开关或电器。有即时危险时，在安全地点拨打美国 911，并联系楼宇紧急渠道。这里的对话不会替你报警。'),
  'dishwasher':('If there are no leaks or unusual smells, look for a dish blocking the door. Close the door normally without forcing it. Check the display for Control Lock or Delay Start and use the instructions on your model’s panel. If the cycle still won’t start, leave the machine for maintenance.','如果没有漏水或异味，看看有没有餐具挡住门，正常关好，不要硬推。检查面板是否显示童锁或延时启动，按本机面板说明操作。如果仍不能启动，请交给物业检查。'),
  'thermostat':('Read the current room temperature, target and mode on the thermostat. If resident adjustments are allowed, select the intended mode and a comfortable target using the normal controls. A blank display, persistent loss of heat or unsafe indoor conditions need building support.','看一下温控器显示的室温、目标温度和模式。若住户有调节权限，可用日常控制键选所需模式和舒适的目标温度。若屏幕不亮、持续没有供暖或室内温度已不安全，请联系楼宇值班人员。'),
  'wifi':('On your own device, check that Wi-Fi is on and airplane mode is off. Select the residence network you recognize and reconnect. If other devices are also affected, tell building support which network and when it stopped working. Keep passwords out of the request.','在你自己的设备上确认 Wi-Fi 已开启、飞行模式已关闭，选择你认识的宿舍网络重新连接。如果其他设备也无法连接，可告诉楼宇支持人员网络名称和开始故障的时间。不要填写密码。'),
}
def hazard(text):
    # Ignore only narrow, explicit negatives; ambiguous statements stay on the cautious branch.
    text=unicodedata.normalize('NFKC',text).lower().replace('’',"'")
    text=re.sub(r"\b(?:no|without)\s+(?:a\s+)?(?:smoke|sparks?|leaks?|humming|burning smell)\b",' ',text)
    text=re.sub(r'(?:没有|沒有|未见|无)(?:冒烟|火花|漏水|嗡响|异味|焦味)',' ',text)
    if re.search(r'\b(?:fire|flames?|smok(?:e|ing)|sparks?|sparking|flood(?:ing|ed)?|electrocut\w*|gas (?:odor|odour|leak|smell)|(?:smell|odor|odour)(?:s)? (?:of |like )?gas|carbon monoxide|electric(?:al)? shock|burn(?:t|ing) (?:odor|odour|smell)|smells? (?:like (?:something )?burning|burnt)|rotten eggs?)\b|燃气|煤气|瓦斯|冒烟|着火|起火|火花|焦[糊臭味]|烧焦|漏电|触电|一氧化碳|严重积水|水淹|煤氣|冒煙',text):return 'urgent'
    if re.search(r'\b(?:hum(?:s|ming)?|buzz(?:es|ing)?|jam(?:s|med)?|stuck|already (?:tried|reset)|reset (?:failed|didn.t work)|leak(?:s|ing|ed)?|wet|shock|tingl\w*|tripp(?:ing|ed) again|keeps? tripping|too hot to touch|overheating|broken glass|exposed wir\w*)\b|嗡|蜂鸣|卡住|卡死|复位.*(?:无效|没用|没反应|还是)|已经.{0,4}复位|堵住|漏水|积水|反复跳|再次跳|又跳|过热|烫手|碎玻璃|裸线|麻手|異味|异味',text):return 'service'
    return None

def answer(actor,token,text,choice,lang,device=None):
    if lang not in ('en','zh') or not isinstance(text,str) or not isinstance(choice,str) or len(text)>600 or len(choice)>32 or not (bool(text.strip()) ^ bool(choice)):raise ValueError('message')
    ix=int(lang=='zh');stage,topic=unpack(actor,token);text=text.strip();route='guide'
    options={'start':list(EXAMPLES),'unknown':list(EXAMPLES),'confirm':['yes','different'],'screen':['silent','hum','unsure'],'model':['manual','ez','other'],'result':['failed'],'service':[],'urgent':[]}
    if choice and choice not in options.get(stage,[]):raise ValueError('choice')
    flag=hazard(text)
    if flag=='urgent' or stage=='urgent':node='urgent'
    elif flag or stage=='service':node='service'
    elif device and stage=='start':
        topic=device['topic']
        if choice and choice!=topic:raise ValueError('choice')
        if device['profile']=='reference':node='reference'
        else:node='screen' if topic=='disposal' else topic
    elif device and stage=='screen' and choice=='silent':
        node=device['profile'] if device['profile'] in ('manual','ez') else 'reference'
    elif stage in ('start','unknown'):
        topic=choice or closest(text)
        if not topic and text:
            topic=local_model_topic(text)
            if topic:route='ollama'
        if not topic:node='unknown';topic=''
        elif choice:node='screen' if topic=='disposal' else topic
        else:node='confirm'
    elif stage=='result' and re.fullmatch(r"(?:it works(?: now| again)?|it is fixed|it.s fixed|fixed|resolved|working now|好了|已经好了|已经解决了?|可以用了|恢复正常了?)[.!。！ ]*",text,re.I):node='resolved'
    elif stage=='confirm':
        if choice=='different':node='unknown';topic=''
        elif choice=='yes' or re.fullmatch(r'(yes|yep|correct|是|是的|对|对的|就是这个)[.!。！ ]*',text,re.I):node='screen' if topic=='disposal' else topic
        else:node='confirm'
    elif stage=='screen':
        node='model' if choice=='silent' else 'service' if choice in ('hum','unsure') else 'screen'
    elif stage=='model':
        node={'manual':'manual','ez':'ez','other':'modelstop'}.get(choice,'model')
    else:node='service'
    after='result' if node in ('manual','ez','dishwasher','thermostat','wifi') else 'service' if node in ('modelstop','reference') else node
    translations=[msg+(' '+LABELS[topic][i] if node=='confirm' else '') for i,msg in enumerate(MESSAGES[node])]
    message=translations[ix]
    source=(('NYSEG',GAS) if node=='urgent' and re.search(r'gas|rotten egg|燃气|煤气|煤氣|瓦斯',text,re.I) else None if node=='urgent' else ('InSinkErator',JAM) if node=='service' and topic=='disposal' else SOURCES.get(topic))
    if device and node not in ('urgent','service'):source=(device['brand'],device['manual'])
    return {'node':node,'message':message,'translations':translations,'options':[{'id':k,'label':LABELS[k][ix],'translations':LABELS[k]} for k in options.get(after,[])],
            'stage':after,'state':pack(actor,after,topic),'topic':topic,'category':{'disposal':'appliances','dishwasher':'appliances','thermostat':'general','wifi':'general'}.get(topic,'general'),
            'source':source,'route':route}

