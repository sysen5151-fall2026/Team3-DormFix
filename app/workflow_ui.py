"""Local workflow and attachment controls shared by all web roles."""
import html
from datetime import datetime, timezone
from urllib.parse import urlencode


def esc(value):
    return html.escape(str(value if value is not None else ''))


def timestamp(value):
    try:
        parsed=datetime.fromisoformat(value)
        return parsed.replace(tzinfo=timezone.utc).timestamp() if parsed.tzinfo is None else parsed.timestamp()
    except (TypeError,ValueError):
        return 0


def age_seconds(value, now=None):
    start=timestamp(value)
    return max(0,(now or datetime.now(timezone.utc)).timestamp()-start) if start else None


def duration(seconds):
    if seconds is None: return 'Unknown'
    minutes=int(seconds//60)
    if minutes<1: return 'Less than 1 min'
    if minutes<60: return f'{minutes} min'
    hours=minutes//60
    if hours<24: return f'{hours} hr {minutes%60} min'
    return f'{hours//24} d {hours%24} hr'


def age_details(ticket):
    created=duration(age_seconds(ticket.get('submitted_at')))
    result=f"<div class='ticket-aging'><span title='{esc(ticket.get('submitted_at'))}'>Submitted <strong>{created}</strong> ago</span>"
    if ticket.get('status')=='Awaiting resident confirmation':
        waiting=age_seconds(ticket.get('awaiting_since'))
        result+=f"<span class='waiting-age' title='{esc(ticket.get('awaiting_since'))}'>Awaiting confirmation <strong>{duration(waiting)}</strong></span>"
    return result+'</div>'


def photo_picker(identifier):
    key=esc(identifier)
    return f"""<div class='photo-picker'><label for='photos-{key}'>Photos <span class='optional'>(optional)</span></label>
<input id='photos-{key}' class='photo-input' type='file' name='photos' accept='image/jpeg,image/png' multiple aria-describedby='photo-help-{key}'>
<p class='help-text' id='photo-help-{key}'>JPG / PNG · up to 3 per upload, 5 MB each · 6 per request. Photos are resized locally before upload. Avoid personal documents.</p>
<p class='photo-status help-text' role='status' aria-live='polite'></p><div class='photo-previews'></div>
<button type='button' class='secondary clear-photos' hidden>Clear selected photos</button>
<noscript>Enable JavaScript to resize and attach photos. You can still submit a request without photos.</noscript></div>"""


def photo_gallery(ticket, actor):
    photos=ticket.get('photos',[])
    if not photos or not actor: return ''
    parts=[f"<div class='photo-section'><h4>Photos <span class='count-label'>{len(photos)} / 6</span></h4><div class='photo-gallery'>"]
    for photo in photos:
        url='/photo?'+urlencode({'actor':actor,'id':photo['photo_id']})
        kind=esc(photo['kind'])
        parts.append(f"<figure><a href='{esc(url)}' target='_blank' rel='noopener noreferrer'><img src='{esc(url)}' loading='lazy' alt='{kind} for {esc(ticket['ticket_id'])}'></a><figcaption>{kind} · <a href='{esc(url)}' target='_blank' rel='noopener noreferrer'>Open photo</a></figcaption></figure>")
    return ''.join(parts)+'</div></div>'


def workflow_actions(ticket, actor, role, values=None):
    draft=values if values and values.get('ticket_id')==ticket['ticket_id'] else {}
    hidden=f"<input type='hidden' name='actor' value='{esc(actor)}'><input type='hidden' name='ticket_id' value='{esc(ticket['ticket_id'])}'>"
    parts=[]
    pending=ticket.get('pending_access')
    active=ticket['status'] in ('Assigned','In progress')
    if active and (pending or role=='Technician'):
        parts.append("<section class='workflow-panel'><h4>Access arrangement</h4>")
        parts.append(f"<p class='help-text'>Current: <strong>{esc(ticket['availability'])}</strong>. This stays in effect until the resident accepts a coordinated change.</p>")
        if pending:
            parts.append(f"<p class='proposal-note'>Technician proposed: <strong>{esc(pending.get('proposed'))}</strong></p>")
            token=f"<input type='hidden' name='proposal_id' value='{esc(pending.get('proposal_id','legacy'))}'>"
            if pending.get('manager_coordinated'):
                parts.append(f"<p class='proposal-note'>Manager coordinated: <strong>{esc(pending.get('coordinated_option'))}</strong></p>")
                if role=='Resident':
                    parts.append(f"<form method='post'>{hidden}{token}<div class='action-row'><button name='action' value='access_accept'>Accept new time</button><button class='secondary' name='action' value='access_decline'>Keep current time</button></div></form>")
                else:
                    parts.append("<p class='help-text'>Waiting for the resident to accept or decline.</p>")
            elif role=='Manager':
                parts.append(f"<form method='post'>{hidden}{token}<label>Coordinated option<input name='option' maxlength='500' required value='{esc(draft.get('option',pending.get('proposed','')))}'></label><button name='action' value='access_coordinate'>Send to resident for confirmation</button></form>")
            else:
                parts.append("<p class='help-text'>Waiting for manager coordination.</p>")
        else:
            parts.append(f"<form method='post'>{hidden}<label>Propose another access time<input name='proposed' maxlength='500' required placeholder='e.g. Tuesday, 2–4 PM' value='{esc(draft.get('proposed',''))}'></label><button class='secondary' name='action' value='access_propose'>Propose time change</button></form>")
        parts.append('</section>')
    if role=='Manager' and ticket['status']=='Awaiting resident confirmation':
        waiting=age_seconds(ticket.get('awaiting_since'))
        parts.append("<section class='workflow-panel'><h4>Resident confirmation</h4>")
        if waiting is not None and waiting>=72*3600:
            parts.append(f"""<p class='help-text'>No resident confirmation for at least 72 hours. You may review and close this request manually; nothing closes automatically.</p>
<form method='post'>{hidden}<input type='hidden' name='awaiting_since' value='{esc(ticket['awaiting_since'])}'>
<label>Reason for exception closure<textarea name='reason' maxlength='1000' required>{esc(draft.get('reason',''))}</textarea></label>
<label class='check-label'><input type='checkbox' name='confirm_exception' value='yes' required>I reviewed this request and confirm exception closure.</label>
<button class='secondary' name='action' value='exception_close'>Close by manager exception</button></form>""")
        else:
            remaining=duration(72*3600-waiting) if waiting is not None else 'an unknown duration'
            parts.append(f"<p class='help-text'>Manual exception closure becomes available after 72 hours without confirmation. About {remaining} remaining; refresh to check eligibility.</p>")
        parts.append('</section>')
    if role in ('Resident','Technician') and ticket['status']!='Closed' and len(ticket.get('photos',[]))<6:
        kind='repair' if role=='Technician' else 'request'
        parts.append(f"<details class='workflow-panel'><summary>Add {kind} photos</summary><form method='post' enctype='multipart/form-data' data-photo-form>{hidden}<input type='hidden' name='action' value='upload_photos'>{photo_picker(ticket['ticket_id'])}<button>Upload photos</button></form></details>")
    return ''.join(parts)
