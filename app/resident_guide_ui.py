"""Resident guide markup and JSON endpoint shared by both demo entry points."""
import json
from pathlib import Path
from resident_guide import answer
from ticket_service import require_account
import pilot_store
import pilot_views
import spatial

def respond(handler):
    code=200
    try:
        if handler.headers.get_content_type()!='application/json':raise ValueError('format')
        size=int(handler.headers.get('Content-Length') or 0)
        if not 0<size<=8192:raise ValueError('size')
        data=json.loads(handler.rfile.read(size))
        if not isinstance(data,dict) or not isinstance(data.get('actor'),str):raise ValueError('format')
        actor=data['actor'];account=require_account(actor,'Resident')
        if handler.mobile_resident() and actor!='resident.alex':raise PermissionError('resident_required')
        if data.get('op')=='lookup':
            asset=spatial.equipment(data.get('code',''))
            spatial.check_access(account,asset)
            if asset['topic'] not in pilot_store.GUIDE_TOPICS:raise ValueError('No interactive guide')
            result={'device':pilot_store.find_asset(asset['code'])}
            if asset['unit']:
                home=spatial.HOMES[asset['unit']]
                result['device'].update(building=home['building'],room=home['number'])
        elif data.get('op') in ('resolved','draft','abandoned'):
            result=pilot_store.disposition(actor,data.get('sid'),data['op'])
            if data['op']=='draft':
                result['html']=pilot_views.checklist(result,lang=data.get('lang','en'))
        elif 'sid' in data:
            if data.get('device'):
                asset=spatial.equipment(data['device'])
                spatial.check_access(account,asset)
                if asset['topic'] not in pilot_store.GUIDE_TOPICS:raise ValueError('No interactive guide')
            result=pilot_store.turn(actor,data)
        else:
            result=answer(actor,data.get('state',''),data.get('text',''),data.get('choice',''),data.get('lang','en'))
    except PermissionError:code,result=403,{'error':'resident_required'}
    except (ValueError,UnicodeError,TypeError) as exc:
        code,result=400,{'error':'restart' if str(exc)=='state' else 'invalid_message'}
    raw=json.dumps(result,ensure_ascii=False).encode()
    handler.send_response(code)
    handler.send_header('Content-Type','application/json; charset=utf-8')
    handler.send_header('Cache-Control','no-store')
    handler.send_header('Content-Length',str(len(raw)))
    handler.end_headers();handler.wfile.write(raw)

