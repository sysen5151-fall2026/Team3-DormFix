"""Manager equipment desk, printable QR labels and resident handoff display."""
from functools import lru_cache
from html import escape
from urllib.parse import urlencode
from pathlib import Path
import ipaddress
import spatial
from pilot_store import TOPICS,PROFILES,CHECKS,OUTCOMES,assets,metrics,ticket_note,find_asset
from vendor_qr import QRCode, QRErrorCorrectLevel, QR8bitByte

def e(v):return escape(str(v),quote=True)
def opt(items,value):
    return ''.join(f'<option value="{e(k)}"'+(' selected' if k==value else '')+f'>{e(v)}</option>' for k,v in items.items())

def equipment_form(actor,asset=None,editing=False):
    asset=asset or {};code=asset.get('code','')
    room_field=''
    if not asset.get('unit'):
        rooms={'':'Registry only',**spatial.installation_rooms()}
        room_field=f'<label class="pilot-wide">Installed in<select name="placement">{opt(rooms,asset.get("placement",""))}</select></label>'
    return f"""<form method="post" class="pilot-reg">
    <input type="hidden" name="actor" value="{e(actor)}"><input type="hidden" name="action" value="register_asset"><input type="hidden" name="edit_code" value="{e(code) if editing else ''}">
    <label>Equipment code<input name="code" required maxlength="32" pattern="[A-Za-z0-9-]{{3,32}}" placeholder="DFX-301" value="{e(code)}" {'readonly' if editing else ''}></label>
    <label>Equipment type<select name="topic">{opt(TOPICS,asset.get('topic'))}</select></label>
    <label>Brand<input required name="brand" maxlength="65" value="{e(asset.get('brand',''))}"></label>
    <label>Model / configuration<input required name="model" maxlength="110" value="{e(asset.get('model',''))}"></label>
    {room_field}<label class="pilot-wide">Manufacturer manual URL (optional)<input name="manual" type="url" placeholder="https://…" value="{e(asset.get('manual',''))}"></label>
    <label class="pilot-wide">Guide for this unit<select name="profile">{opt(PROFILES,asset.get('profile','standard'))}</select></label>
    <label class="pilot-wide pilot-check"><input type="checkbox" name="verified" value="yes">I checked the unit’s label, control type and matching manual before choosing a reset guide.</label>
    <button type="submit">Save equipment</button></form>"""

def manager_tools(actor,values=None):
    form=values if values and values.get('action')=='register_asset' else {}
    stats=metrics()
    cards=[('Consultations',stats['total']),('Resident confirmed fixed',stats['resolved']),('Draft only',stats['draft']),('Ticket submitted',stats['submitted']),('Open now',stats['open']),('Left / inactive',stats['abandoned']),('Emergency referral',stats['urgent'])]
    tiles=''.join(f'<div><dt>{e(name)}</dt><dd>{n}</dd></div>' for name,n in cards)
    regs=[]
    rooms=spatial.installation_rooms()
    for a in assets():
        qry=urlencode({'actor':actor,'code':a['code']})
        placement=rooms.get(f"{a['unit']}|{a['level']}|{a['area']}",'Equipment registry')
        invalid_edit=bool(form and form.get('edit_code')==a['code'])
        regs.append(f"""<li><div class="pilot-row"><span><b><a href="/asset?{e(qry)}">{e(a['code'])}</a></b> · {e(a['brand'])} {e(a['model'])}<small class="asset-place">{e(placement)}</small></span>
          <a href="/equipment-label?{e(qry)}" target="_blank" rel="noopener">QR / print label</a></div>
          <details {'open' if invalid_edit else ''}><summary>Edit equipment</summary>{equipment_form(actor,form if invalid_edit else a,editing=True)}</details></li>""")
    return f"""<section class="card pilot-section" id="guide-outcomes"><h2>Self-service outcomes</h2><dl class="pilot-metrics">{tiles}</dl>
    <p>All consultations since tracking began in this database. Each appears in one outcome. Leaving is recorded on New question or after 30 minutes with no further activity. A draft counts as submitted only after a ticket is saved.</p>
    <small>Drafts prepared at any time: {stats['prepared']} · Refresh this page for the latest counts.</small></section>
    <section class="card pilot-section" id="guide-equipment"><h2>Equipment and QR labels</h2>
    <details {'open' if form and not form.get('edit_code') else ''}><summary>Register equipment</summary>{equipment_form(actor,form if not form.get('edit_code') else None)}</details><ul class="pilot-assets">{''.join(regs)}</ul></section>"""

@lru_cache(maxsize=96)
def qr_svg(link):
    qr=QRCode(None,QRErrorCorrectLevel.M)
    qr.addData(QR8bitByte(link));qr.make()
    side=qr.getModuleCount()+8
    cells=''.join(f'M{x+4},{y+4}h1v1h-1z' for y,row in enumerate(qr.modules) for x,on in enumerate(row) if on)
    return f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Equipment QR code" viewBox="0 0 {side} {side}" shape-rendering="crispEdges"><rect width="{side}" height="{side}" fill="white"/><path fill="black" d="{cells}"/></svg>'

def label_page(code,base):
    a=find_asset(code);link=base+'/asset?'+urlencode({'code':a['code']})
    local=base.startswith(('http://127.0.0.1:','http://localhost:'))
    note=('This label opens on this computer. To scan with a phone, start the dedicated mobile demo and print its label.' if local else 'Use the phone camera while connected to the same trusted Wi-Fi as this demo computer.')
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DormFix · {e(code)}</title>
    <style>body{{max-width:32rem;margin:3rem auto;padding:0 1rem;font:16px/1.5 system-ui;color:#20243b}}article{{border:2px solid #222;border-radius:12px;text-align:center;padding:1.4rem}}svg{{width:min(68vw,240px);height:auto}}h1,p{{margin:.35rem 0}}small{{display:block}}nav{{margin-top:1.2rem}}button,a{{font:inherit;margin-right:1rem}}@media print{{nav{{display:none}}body{{margin:1cm}}article{{max-width:8cm;break-inside:avoid}}svg{{width:5cm}}}}</style>
    <article><small>DormFix · Equipment record</small><h1>{e(a['code'])}</h1><p>{e(a['brand'])} · {e(a['model'])}</p>{qr_svg(link)}<p>Scan for equipment details · 扫码查看设备档案</p></article>
    <nav><p>{e(note)}</p><button onclick="window.print()">Print label</button><a href="{e(link)}">Open equipment record</a></nav></html>"""

def ticket_details(tid):
    note=ticket_note(tid)
    if not note:return ''
    device,checks=note
    identity='' if not device else f"<p>Equipment · {e(device['code'])} · {e(device['brand'])} {e(device['model'])}</p>"
    items=''.join(f'<li>{e(CHECKS[k][0])} — <strong>{e(OUTCOMES[v][0])}</strong></li>' for k,v in checks.items() if k!='other')
    if 'other' in checks:
        other=checks['other'];items+=f"<li>{e(other['text'])} — <strong>{e(OUTCOMES[other['outcome']][0])}</strong></li>"
    body='<ul>'+items+'</ul>' if items else '<p>No attempted checks were recorded by the resident.</p>'
    return f'<section class="pilot-note"><h4>Resident-reported troubleshooting</h4>{identity}{body}</section>'

def checklist(info,values=None,lang='en'):
    values=values or {};ix=int(lang=='zh');device=info.get('device')
    who='' if not device else f"<p data-equipment='yes'>{e(device['code'])} · {e(device['brand'])} {e(device['model'])}</p>"
    opts=[]
    for step in info['steps']:
        key=step['id'];inactive='未尝试 / 不记录' if ix else 'Not tried / omit'
        labels={'':inactive,**{k:v[ix] for k,v in OUTCOMES.items()}}
        done=values.get('guide_done_'+key)=='yes'
        tick=' checked' if done else ''
        enabled=' required' if done else ' disabled'
        result_label='检查结果' if ix else 'Outcome'
        opts.append(f"<div class='pilot-attempt'><label class='pilot-tick'><input type='checkbox' name='guide_done_{e(key)}' value='yes'{tick}>{e(step['label'][ix])}</label><label>{result_label}<select name='guide_step_{e(key)}' data-step-label='{e(step['label'][ix])}'{enabled}>{opt(labels,values.get('guide_step_'+key,''))}</select></label></div>")
    other_label='其他已经做过的检查（可选）' if ix else 'Another check you already tried (optional)'
    outcome_label='该检查的结果' if ix else 'Result of that check'
    other_opts={'':('不记录' if ix else 'Omit'),**{k:v[ix] for k,v in OUTCOMES.items()}}
    opts.append(f"<label>{other_label}<input name='guide_other_note' maxlength='160' value='{e(values.get('guide_other_note',''))}'></label><label>{outcome_label}<select name='guide_other_outcome'>{opt(other_opts,values.get('guide_other_outcome',''))}</select></label>")
    title='已尝试的检查与结果' if ix else 'Checks you actually tried'
    hint='只记录你实际做过的检查，可留空。' if ix else 'Choose a result only for checks you actually tried. You can leave everything blank.'
    return f"<fieldset class='pilot-checks'><legend>{title}</legend>{who}<p>{hint}</p>{''.join(opts)}</fieldset>"

