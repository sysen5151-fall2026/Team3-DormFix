(() => {
  'use strict';
  const panel = document.getElementById('resident-guide');
  const ticketForm = document.querySelector('#new-request form');
  if (!panel || !ticketForm) return;
  const el = id => document.getElementById('rg-' + id);
  const input = el('input'), log = el('log'), ask = el('form');
  let lang = 'en', langPicked = false;
  let state = '', stage = 'start', category = 'general', busy = false, generation = 0;
  let controller, choices, notes = [], transferred = false, categoryEdited = false;
  const t = (en, zh) => lang === 'zh' ? zh : en;
  const field = name => ticketForm.elements.namedItem(name);
  const boundDevice=field('equipment')?.value || '';
  if(boundDevice)el('device-form').hidden=true;
  field('category').addEventListener('change', () => { categoryEdited = true; });
  const examples = {
    disposal: ['Garbage disposal', '厨房垃圾处理器'], dishwasher: ['Dishwasher', '洗碗机'],
    thermostat: ['Thermostat', '温控器'], wifi: ['Wi-Fi', '无线网络']
  };
  const freshId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
  let sid=freshId(),device=null,equipmentLookup=0;
  async function outcome(op) {
    const res=await fetch('/_dormfix/guide',{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({actor:field('actor').value,op,sid,lang})});
    if(!res.ok)throw new Error(op);
    return res.json();
  }
  function showDevice(){
    const card=el('device-card');card.replaceChildren();card.hidden=!device;
    if(!device)return;
    const title=document.createElement('strong');title.textContent=device.code+' · '+device.brand+' '+device.model;
    const note=document.createElement('p');note.textContent=t('Match this card to the equipment label before following its guide.','请先确认设备铭牌与这张卡一致，再按指引操作。');
    const a=document.createElement('a');a.href=device.manual;a.rel='noopener noreferrer';a.target='_blank';a.textContent=t('Manufacturer instructions','查看厂家说明');
    card.append(title,note);
    if(device.manual)card.append(a);
  }
  async function loadDevice(code){
    if(!code.trim() || busy || state)return;
    const request=++equipmentLookup;
    busy=true;controls();
    try{
      const res=await fetch('/_dormfix/guide',{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({actor:field('actor').value,op:'lookup',code:code.trim()})});
      if(!res.ok)throw new Error('lookup');
      const data=await res.json();if(request!==equipmentLookup)return;
      device=data.device;el('device-code').value=device.code;labels();setStatus('');
    }catch(error){if(request===equipmentLookup){device=null;labels();setStatus(t('Device not found. Check the code or ask without a label.','未找到该设备。请核对编号，也可以直接提问。'));}}
    finally{if(request===equipmentLookup){busy=false;controls();}}
  }
  function setStatus(value) { el('status').textContent = value; }
  function quick(container, id, label, translated) {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'secondary';
    b.textContent = label; b.guideTranslations = translated; b.addEventListener('click', () => send('', id, b.textContent)); container.append(b);
  }
  function labels() {
    panel.lang = lang;
    panel.querySelectorAll('.rg-bubble p,.rg-choices button').forEach(item => {
      if(item.guideTranslations) item.textContent=t(...item.guideTranslations);
    });
    el('title').textContent = t('Ask the repair assistant', '问问维修助手');
    el('intro').textContent = t('Try a self-service check before opening a maintenance request.', '先描述故障，试试能否自行解决。需要时可以继续报修。');
    el('lang').textContent = t('中文', 'English'); el('lang').setAttribute('aria-label',t('切换为中文','Switch to English'));
    panel.querySelector('.rg-label').textContent=t('Your question','你的问题');
    input.placeholder=t('e.g. My kitchen disposal stopped working','例如：厨房水槽下面的垃圾处理器不转了');
    el('send').textContent=t('Ask','询问'); el('draft').textContent=t('Prepare a repair request','准备报修草稿');
    el('resolved').textContent=t('It’s fixed','已经解决'); el('reset').textContent=t('New question','重新提问');
    el('device-label').textContent=t('Equipment code (optional)','设备编号（可选）');el('device-go').textContent=t('Find device','查找设备');
    showDevice();
    el('options').replaceChildren();
    if(stage==='start' && device)quick(el('options'),device.topic,t('Start check for this device','开始排查这台设备'));
    else if (stage==='start' && !boundDevice) Object.entries(examples).forEach(([k,v]) => quick(el('options'),k,t(...v)));
  }
  function controls() {
    const active = !['draft','resolved','urgent','service'].includes(stage);
    el('device-form').hidden=Boolean(boundDevice) || stage!=='start';el('device-go').disabled=busy;
    ask.hidden=!active;
    el('resolved').hidden=stage!=='result';
    el('draft').hidden=!notes.length || transferred || ['urgent','resolved'].includes(stage);
    el('reset').hidden=stage==='start' && !busy && !notes.length && !device;
    input.disabled=busy; el('send').disabled=busy;
    panel.querySelectorAll('#rg-options button,.rg-choices button,#rg-draft,#rg-resolved').forEach(b => { b.disabled=busy; });
  }
  function bubble(who, value, source, urgent=false) {
    const box=document.createElement('div'); box.className='rg-bubble '+who+(urgent?' urgent':'');
    const name=document.createElement('strong'); name.textContent=who==='user'?t('You','你'):t('DormFix assistant','DormFix 助手');
    const p=document.createElement('p'); p.textContent=value;
    box.append(name,p);
    if (source) {const a=document.createElement('a'); a.href=source[1]; a.target='_blank'; a.rel='noopener noreferrer'; a.textContent=t('Guide: ','查看指引：')+source[0]; box.append(a);}
    log.append(box); log.scrollTop=log.scrollHeight;
    return box;
  }
  async function send(text, choice='', label='') {
    if (busy || (!text && !choice)) return;
    if (!langPicked && /[\u3400-\u9fff]/.test(text) && lang!=='zh') {lang='zh'; labels();}
    const mine=++generation;
    controller=new AbortController();
    const timeout=setTimeout(()=>controller.abort(),8000);
    busy=true; controls(); setStatus(t('Checking…','正在查看…'));
    try {
      const res=await fetch('/_dormfix/guide',{method:'POST',cache:'no-store',signal:controller.signal,
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({actor:field('actor').value,state,text,choice,lang,sid,device:device?.code || ''})});
      const data=await res.json();
      if(mine!==generation) return;
      if(!res.ok) throw new Error(data.error || 'connection');
      if(choices) {choices.remove(); choices=null;}
      const residentText=text || label;
      notes.push(residentText); bubble('user',residentText);
      state=data.state; stage=data.stage; category=data.category;
      const box=bubble('assistant',data.message,data.source,stage==='urgent');
      box.children[1].guideTranslations=data.translations;
      if(data.options.length) {
        choices=document.createElement('div');choices.className='rg-choices';
        data.options.forEach(o=>quick(choices,o.id,o.label,o.translations));box.append(choices);
      }
      input.value='';el('options').replaceChildren();setStatus('');
      log.scrollTop=log.scrollHeight;
    } catch(error) {
      if(mine!==generation) return;
      setStatus(error.message==='restart'?t('This conversation expired. Select New question to start again.','对话已过期，请点“重新提问”。'):
        t('The guide could not respond. Retry, or use the form below. For immediate danger, use your emergency channel.','助手暂时无法回答，可以重试或使用下方表单。如有即时危险，请联系紧急渠道。'));
    } finally {clearTimeout(timeout);if(mine===generation){busy=false;controls();}}
  }
  ask.addEventListener('submit',e=>{e.preventDefault();send(input.value.trim());});
  el('lang').addEventListener('click',()=>{
    langPicked=true;lang=lang==='zh'?'en':'zh';labels();controls();
    if(state && stage!=='resolved') setStatus('');
  });
  ticketForm.addEventListener('change',event=>{
    const box=event.target;
    if(!box.name?.startsWith('guide_done_'))return;
    const select=field('guide_step_'+box.name.slice('guide_done_'.length));
    if(!select)return;
    select.disabled=!box.checked;select.required=box.checked;
    if(!box.checked)select.value='';
  });
  el('device-form').addEventListener('submit',e=>{e.preventDefault();loadDevice(el('device-code').value);});
  el('reset').addEventListener('click',()=>{
    if(state && !['draft','resolved','urgent'].includes(stage)) outcome('abandoned').catch(()=>{});
    generation++;equipmentLookup++;if(controller)controller.abort();busy=false;
    sid=freshId();state='';stage='start';category='general';device=null;notes=[];transferred=false;choices=null;
    el('device-code').value='';input.value='';log.replaceChildren();setStatus('');labels();controls();input.focus();
    if(boundDevice)loadDevice(boundDevice);
  });
  async function finish(kind){
    if(busy || transferred || !state || ['urgent','resolved','draft'].includes(stage))return;
    if(kind==='draft' && field('guide_sid').value && field('guide_sid').value!==sid && !window.confirm(t('Replace the previous troubleshooting checklist in this form? Existing description and location stay in the draft.','替换这张草稿里原有的排查步骤吗？已填写的描述和地点会保留。')))return;
    busy=true;const mine=generation;controls();el('reset').disabled=true;
    try{
      const data=await outcome(kind);
      if(mine!==generation)return;
      if(choices)choices.remove();choices=null;
      if(kind==='resolved'){
        stage='resolved';
        setStatus(t('You marked this issue fixed. No ticket was created.','已记录自行解决，没有创建工单。'));el('reset').focus();
      }else{
        const desc=field('description'),previous=desc.value.trim();
        const observations=notes.filter(item=>!['Start check for this device','开始排查这台设备'].includes(item));
        const equipment=device && examples[device.topic] ? examples[device.topic][lang==='zh'?1:0]+' ('+device.code+')' : '';
        const summary=[equipment, observations.join(' / ')].filter(Boolean).join(' · ') || t('Equipment needs service','设备需要维修');
        desc.value=previous?previous+'\n'+summary:summary;
        if(boundDevice && field('spatial_note')) {
          const notesField=field('spatial_note');
          notesField.value=[notesField.value.trim(),summary].filter(Boolean).join('\n').slice(0,1200);
          notesField.dispatchEvent(new Event('input',{bubbles:true}));
        }
        if(!boundDevice && !previous && !categoryEdited && [...field('category').options].some(option=>option.value===category))field('category').value=category;
        if(!boundDevice && device?.building){field('building').value=device.building;field('room').value=device.room;}
        field('guide_sid').value=sid;field('guide_lang').value=lang;
        // This fragment is generated on the same origin by checklist(), which escapes all asset values.
        document.getElementById('rg-ticket-checks').innerHTML=data.html;
        desc.dispatchEvent(new Event('input',{bubbles:true}));transferred=true;stage='draft';
        setStatus(t('Draft ready. Record only the checks you actually tried, then review and submit.','草稿已准备好。只记录实际尝试的步骤，再检查并确认提交。'));
        const requestPanel=document.getElementById('new-disclosure');
        if(requestPanel)requestPanel.open=true;
        document.getElementById('rg-ticket-checks').scrollIntoView({block:'center'});desc.focus({preventScroll:true});
      }
    }catch(error){setStatus(t('Could not save the outcome. Try again; your form is still here.','未能保存结果。请重试，已填内容仍在。'));}
    finally{busy=false;el('reset').disabled=false;controls();}
  }
  el('resolved').addEventListener('click',()=>finish('resolved'));
  el('draft').addEventListener('click',()=>finish('draft'));
  labels();controls();
  const tag=boundDevice || new URLSearchParams(location.search).get('device');
  if(tag)loadDevice(tag);
})();
