(() => {
  'use strict';
  const images = new Map();
  const views = new Map();
  const clamp = value => Math.max(0, Math.min(1, value));
  const round = value => Math.round(clamp(value) * 10000) / 10000;

  function source(name) {
    if (!images.has(name)) {
      const image = new Image();
      image.addEventListener('load', () => {
        for (const item of views.values()) if (item.data.plan === name) paint(item);
      });
      images.set(name, image);
      image.src = '/assets/floor-' + encodeURIComponent(name) + '.png';
    }
    return images.get(name);
  }
  function frame(item) {
    const rect = item.canvas.getBoundingClientRect();
    const [, , roomW, roomH] = item.data.bounds;
    const editable = item.canvas.dataset.editable === '1';
    const padX = editable ? 68 : 44;
    const padY = editable ? 42 : 34;
    const scale = Math.min(Math.max(10, rect.width - padX) / roomW, Math.max(10, rect.height - padY) / roomH);
    return {rect, w: roomW*scale, h: roomH*scale, x:(rect.width-roomW*scale)/2, y:(rect.height-roomH*scale)/2};
  }
  function paint(item) {
    const {canvas, data} = item;
    const {rect, x, y, w, h} = frame(item);
    if (w <= 0 || h <= 0) return;
    const density = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.round(rect.width*density), height = Math.round(rect.height*density);
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    const ctx = canvas.getContext('2d');
    ctx.setTransform(density, 0, 0, density, 0, 0);
    ctx.clearRect(0, 0, rect.width, rect.height);
    const image = source(data.plan);
    if (image.complete && image.naturalWidth) ctx.drawImage(image, ...data.bounds, x, y, w, h);
    ctx.strokeStyle = 'rgba(38, 33, 30, 0.28)';
    ctx.lineWidth = 1.25;
    ctx.strokeRect(x, y, w, h);
    const colors = getComputedStyle(canvas);
    const ink = colors.getPropertyValue('--marker').trim() || '#b31b1b';
    const editable = canvas.dataset.editable === '1';
    if (editable || data.wall) {
      const labels = [
        ['top', 'TOP', x + w / 2, Math.max(10, y - 9), 'center', 'middle'],
        ['bottom', 'BOTTOM', x + w / 2, Math.min(rect.height - 9, y + h + 10), 'center', 'middle'],
        ['left', 'LEFT', Math.max(16, x - 18), y + h / 2, 'center', 'middle'],
        ['right', 'RIGHT', Math.min(rect.width - 18, x + w + 19), y + h / 2, 'center', 'middle'],
      ];
      ctx.font = '700 10px Inter, "Segoe UI", sans-serif';
      for (const [side, text, lx, ly, align, base] of labels) {
        ctx.textAlign = align;
        ctx.textBaseline = base;
        ctx.fillStyle = data.wall === side ? ink : 'rgba(92, 82, 74, 0.72)';
        ctx.fillText(text, lx, ly);
      }
    }
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    const sides = {top:[x,y,x+w,y],right:[x+w,y,x+w,y+h],bottom:[x,y+h,x+w,y+h],left:[x,y,x,y+h]};
    if (sides[data.wall]) {
      const [x1,y1,x2,y2]=sides[data.wall];
      ctx.save();
      ctx.strokeStyle = ink;
      ctx.globalAlpha = 0.24;
      ctx.lineWidth = 11;
      ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();
      ctx.globalAlpha = 1;
      ctx.lineWidth = 4.5;
      ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();
      ctx.restore();
    }
    const mark=item.moving || data.mark;
    if (!mark?.points.length) return;
    if (mark.kind==='point') {
      const [a,b]=mark.points[0], px=x+a*w, py=y+b*h;
      ctx.save();
      ctx.beginPath();ctx.arc(px,py,14,0,Math.PI*2);ctx.fillStyle=ink;ctx.globalAlpha=.2;ctx.fill();
      ctx.globalAlpha=1;
      ctx.beginPath();ctx.arc(px,py,7.5,0,Math.PI*2);ctx.fillStyle=ink;ctx.fill();
      ctx.strokeStyle='#fff';ctx.lineWidth=2.5;ctx.stroke();
      ctx.restore();
      return;
    }
    ctx.save();
    ctx.beginPath();
    mark.points.forEach(([a,b],i)=>{if(i)ctx.lineTo(x+a*w,y+b*h);else ctx.moveTo(x+a*w,y+b*h)});
    if(!item.moving){ctx.closePath();ctx.fillStyle=ink;ctx.globalAlpha=.26;ctx.fill();ctx.globalAlpha=1}
    ctx.strokeStyle='rgba(255,255,255,0.8)';ctx.lineWidth=5.5;ctx.stroke();
    ctx.strokeStyle=ink;ctx.lineWidth=3;ctx.stroke();
    ctx.restore();
  }
  function pointer(item,event,insideRequired) {
    const {rect,x,y,w,h}=frame(item);
    const a=(event.clientX-rect.left-x)/w, b=(event.clientY-rect.top-y)/h;
    if (insideRequired && (a<0 || a>1 || b<0 || b>1)) return null;
    return [round(a),round(b)];
  }
  function closedOutline(points) {
    const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
    const w=Math.max(...xs)-Math.min(...xs),h=Math.max(...ys)-Math.min(...ys);
    if(Math.hypot(w,h)<.024) return null;
    const size=Math.abs(points.reduce((sum,p,i)=>{
      const q=points[(i+1)%points.length];return sum+p[0]*q[1]-p[1]*q[0];
    },0))*.5;
    if(points.length<4 || size<Math.max(.00035,w*h*.13)) {
      const rx=Math.max(.024,w/2),ry=Math.max(.024,h/2);
      const cx=Math.max(rx,Math.min(1-rx,Math.min(...xs)+w*.5)),cy=Math.max(ry,Math.min(1-ry,Math.min(...ys)+h*.5));
      return Array.from({length:32},(_,i)=>[round(cx+rx*Math.cos(i*Math.PI/16)),round(cy+ry*Math.sin(i*Math.PI/16))]);
    }
    const stride=Math.ceil(points.length/64);
    return points.filter((_,index)=>index%stride===0);
  }
  function editor(item) {
    const canvas=item.canvas, form=canvas.closest('form'), pane=canvas.closest('.map-details');
    const raw=form.elements.namedItem('map_mark'), status=pane.querySelector('[data-mark-status]');
    const pills=pane.querySelector('[data-mark-pills]');
    const undo=pane.querySelector('[data-undo]'),clear=pane.querySelector('[data-clear]'), stack=[];
    const wall=form.elements.namedItem('wall_side'), height=form.elements.namedItem('wall_height');
    const wallButtons=Array.from(pane.querySelectorAll('[data-wall-pick]'));
    let mode=pane.dataset.defaultMode==='area'?'area':'point', pointerId=null;
    function syncPills() {
      if(!pills)return;
      pills.replaceChildren();
      const labels=[];
      if(wall && wall.value) labels.push(wall.selectedOptions[0].textContent.replace(' on plan',''));
      if(height && height.value) labels.push(height.selectedOptions[0].textContent);
      if(item.data.mark) labels.push(item.data.mark.kind==='point'?'Pin placed':'Area outlined');
      for(const text of labels){
        const tag=document.createElement('span');tag.className='mark-pill';tag.textContent=text;pills.append(tag);
      }
    }
    function syncWallButtons() {
      const current=wall?wall.value:'';
      for(const btn of wallButtons)btn.setAttribute('aria-pressed',String(btn.dataset.wallPick===current));
    }
    function update() {
      raw.value=item.data.mark?JSON.stringify(item.data.mark):'';
      undo.disabled=!stack.length;clear.disabled=!item.data.mark;
      status.textContent=item.data.mark?(item.data.mark.kind==='point'?'One location pinned. Drag or tap again to move it.':'Damage area outlined. Use Undo or Clear to redraw.') :
        (mode==='point'?'Tap inside the room to place a pin.':'Drag around the damaged area on the room plan.');
      syncWallButtons();syncPills();
      paint(item);raw.dispatchEvent(new Event('input',{bubbles:true}));
    }
    function commit(mark){stack.push(item.data.mark);if(stack.length>15)stack.shift();item.data.mark=mark;update()}
    for(const button of pane.querySelectorAll('[data-mode]')){
      button.setAttribute('aria-pressed',String(button.dataset.mode===mode));
      button.addEventListener('click',()=>{
        mode=button.dataset.mode;
        for(const b of pane.querySelectorAll('[data-mode]'))b.setAttribute('aria-pressed',String(b===button));
        update();
      });
    }
    undo.addEventListener('click',()=>{if(stack.length){item.data.mark=stack.pop();update()}});
    clear.addEventListener('click',()=>{if(item.data.mark)commit(null)});
    if(wall)wall.addEventListener('change',()=>{item.data.wall=wall.value;syncWallButtons();syncPills();paint(item)});
    if(height)height.addEventListener('change',syncPills);
    for(const btn of wallButtons){
      btn.addEventListener('click',()=>{
        if(!wall)return;
        wall.value=wall.value===btn.dataset.wallPick?'':btn.dataset.wallPick;
        wall.dispatchEvent(new Event('change',{bubbles:true}));
      });
    }
    pane.querySelector('[data-position]').addEventListener('change',event=>{
      if(event.target.value==='')return;
      const i=Number(event.target.value);
      commit({kind:'point',points:[[[.15,.5,.85][i%3],[.15,.5,.85][Math.floor(i/3)]]]});event.target.value='';
    });
    canvas.addEventListener('pointerdown',event=>{
      if(!event.isPrimary || event.button!==0)return;
      const p=pointer(item,event,true);if(!p)return;
      event.preventDefault();
      if(mode==='point'){commit({kind:'point',points:[p]});return}
      pointerId=event.pointerId;canvas.setPointerCapture(pointerId);item.moving={kind:'area',points:[p]};paint(item);
    });
    canvas.addEventListener('pointermove',event=>{
      if(!item.moving||pointerId!==event.pointerId)return;
      const p=pointer(item,event,false),pts=item.moving.points,last=pts[pts.length-1];
      if(Math.hypot(p[0]-last[0],p[1]-last[1])<.01)return;
      pts.push(p);if(pts.length>120)item.moving.points=pts.filter((_,i)=>i%2===0||i===pts.length-1);
      paint(item);
    });
    canvas.addEventListener('pointerup',event=>{
      if(!item.moving || pointerId!==event.pointerId)return;
      const points=closedOutline([...item.moving.points,pointer(item,event,false)]);
      item.moving=null;pointerId=null;if(points)commit({kind:'area',points});else paint(item);
    });
    canvas.addEventListener('pointercancel',()=>{item.moving=null;pointerId=null;paint(item)});
    pane.addEventListener('toggle',()=>paint(item));update();
  }
  const observer=typeof ResizeObserver==='function'?new ResizeObserver(entries=>{
    for(const entry of entries){const view=views.get(entry.target);if(view)paint(view)}
  }):null;
  for(const canvas of document.querySelectorAll('canvas[data-room-map]')){
    const item={canvas,data:JSON.parse(canvas.dataset.roomMap),moving:null};
    views.set(canvas,item);source(item.data.plan);observer?.observe(canvas);
    if(canvas.dataset.editable==='1')editor(item);
    paint(item);
  }
  window.addEventListener('resize',()=>views.forEach(paint));
  document.addEventListener('dormfix:preview',event=>{
    const box=document.getElementById('review-map');if(!box)return;
    const site=event.detail, item=views.get(box.querySelector('canvas'));
    box.hidden=!site.mark&&!site.wall;
    item.data.mark=site.mark;item.data.wall=site.wall;paint(item);
  });
  const symptom=document.querySelector('#report-form [name=symptom]');
  if(symptom){
    const note=symptom.form.elements.namedItem('spatial_note');
    const chips=Array.from(symptom.form.querySelectorAll('[data-symptom-value]'));
    function syncSymptom(){
      note.required=symptom.value==='Other issue';
      for(const chip of chips)chip.setAttribute('aria-pressed',String(chip.dataset.symptomValue===symptom.value));
    }
    for(const chip of chips){
      chip.addEventListener('click',()=>{
        symptom.value=chip.dataset.symptomValue;
        symptom.dispatchEvent(new Event('change',{bubbles:true}));
        symptom.dispatchEvent(new Event('input',{bubbles:true}));
      });
    }
    symptom.addEventListener('change',syncSymptom);syncSymptom();
  }
})();
