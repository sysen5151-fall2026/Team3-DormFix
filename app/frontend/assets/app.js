(() => {
  'use strict';

  const search = document.getElementById('filter-text');
  const state = document.getElementById('filter-state');
  if (search && state) {
    const cards = Array.from(document.querySelectorAll('.queue [data-state]'));
    const filter = () => {
      const term = search.value.trim().toLowerCase();
      let count = 0;
      for (const card of cards) {
        const show = card.dataset.search.toLowerCase().includes(term) &&
          (!state.value || state.value === card.dataset.state);
        card.hidden = !show;
        if (show) count++;
      }
      document.getElementById('no-matches').hidden = count > 0;
    };
    search.addEventListener('input', filter);
    state.addEventListener('change', filter);
  }

  const form = document.getElementById('report-form');
  if (!form) return;
  const field = name => form.elements.namedItem(name);
  const mapped = field('report_mode')?.value === 'spatial';
  const dialog = document.getElementById('review-dialog');
  const status = document.getElementById('review-status');
  const confirm = document.getElementById('confirm-request');
  const summary = document.getElementById('review-fields');
  const fields = [
    ['description', 'Issue'], ['building', 'Building'], ['room', 'Room'],
    ['category', 'Category'], ['availability', 'Available for entry'],
    ['resident_contact', 'Contact for manager']
  ];
  let reviewed = false;
  let sending = false;
  let generation = 0;

  function invalidate() {
    generation++;
    reviewed = false;
    field('confirmed').value = '';
    confirm.disabled = true;
  }
  form.addEventListener('input', invalidate);
  form.addEventListener('change', invalidate);
  dialog.addEventListener('close', () => { if (!sending) invalidate(); });
  for (const id of ['dismiss-review', 'edit-request']) {
    document.getElementById(id).addEventListener('click', () => dialog.close());
  }
  document.getElementById('load-example')?.addEventListener('click', () => {
    // Keep a resident's equipment consultation attached to its own draft.
    if (field('guide_sid').value) {
      const alert = document.getElementById('review-error');
      alert.textContent = 'This draft includes equipment checks. Submit it or open a new request to use the example.';
      alert.hidden = false;
      return;
    }
    invalidate();
    const sample = {description:'Water is leaking under the kitchen sink.', building:'Maple Hall',
      room:'204', category:'plumbing', availability:'Weekdays after 3 PM'};
    for (const [key, value] of Object.entries(sample)) field(key).value = value;
    document.getElementById('review-error').hidden = true;
    document.getElementById('review-request').focus();
  });

  function addLine(label, value) {
    if (!value) return;
    const row = document.createElement('div');
    const term = document.createElement('dt');
    const description = document.createElement('dd');
    term.textContent = label;
    description.textContent = value;
    row.append(term, description);
    summary.append(row);
  }

  form.addEventListener('submit', async event => {
    if (sending && reviewed) return;
    event.preventDefault();
    if (form.querySelector('input[type=file]')?.dataset.busy === 'yes') return;
    invalidate();
    const current = generation;
    document.getElementById('review-error').hidden = true;
    summary.replaceChildren();
    const photoCount = form.querySelector('input[type=file]')?.files.length;
    if (photoCount) addLine('Photos', String(photoCount));
    const photoBox = document.getElementById('review-photos');
    if (photoBox) photoBox.replaceChildren(...Array.from(form.querySelectorAll('.photo-previews img'), image=>image.cloneNode()));
    for (const selected of form.querySelectorAll('[name^="guide_step_"]:enabled')) {
      if (selected.value) addLine(selected.dataset.stepLabel || 'Equipment check', selected.selectedOptions[0].textContent);
    }
    if (field('guide_other_note')?.value) {
      addLine('Additional check', field('guide_other_note').value + ' · ' + field('guide_other_outcome').selectedOptions[0].textContent);
    }
    const device = document.querySelector('#rg-ticket-checks [data-equipment]');
    if (device) addLine('Equipment', device.textContent);
    status.className = '';
    status.textContent = 'Checking request details…';
    if (!dialog.open) dialog.showModal();
    const body = new URLSearchParams();
    for (const [key] of fields) body.set(key, field(key).value);
    body.set('actor', field('actor').value);
    for(const key of ['guide_sid','submission_key']) body.set(key, field(key).value);
    if(mapped) for(const key of ['report_mode','unit','level','area','part','equipment','symptom','spatial_note','plan_version','wall_side','wall_height','entry_choice','map_mark']) {
      if(field(key)) body.set(key,field(key).value);
    }
    try {
      const response = await fetch('/_dormfix/check', {method:'POST', body});
      const result = await response.json();
      if (current !== generation || !dialog.open) return;
      if (!response.ok || !result.ready) throw Error(result.error || 'Could not verify these details.');
      if(!mapped){
        const site=result.location;
        const verified=site ? {building:site.building,room:site.number,category:site.category} : {};
        for(const [key,label] of fields) addLine(label,verified[key] || field(key).value.trim());
        if(site) addLine('Installed in',site.floor+' · '+site.room_name);
      }
      if(mapped && result.location){
        const site=result.location;
        addLine('Home & location',[site.building+' '+site.number,site.floor,site.room_name].join(' · '));
        addLine('Reported item',[site.label,site.code].filter(Boolean).join(' · '));
        addLine('Issue',site.issue); addLine('Additional details',site.note);
        addLine('Map mark',result.mark_label);
        if(site.wall) addLine('Wall',field('wall_side').selectedOptions[0].textContent);
        if(site.height) addLine('Height',field('wall_height').selectedOptions[0].textContent);
        addLine('Entry preference',field('entry_choice').selectedOptions[0].textContent);
        addLine('Available for entry',field('availability').value);
        addLine('Contact for manager',field('resident_contact').value);
        field('description').value=result.description;
        form.dispatchEvent(new CustomEvent('dormfix:preview',{bubbles:true,detail:site}));
      }
      status.textContent = 'Ready to submit. Your confirmation creates one repair ticket.';
      reviewed = true;
      confirm.disabled = false;
    } catch (error) {
      if (current !== generation) return;
      status.className = 'error';
      status.textContent = error.message || 'Could not check the request. Go back and try again.';
    }
  });
  confirm.addEventListener('click', () => {
    if (!reviewed || sending) return;
    sending = true;
    field('confirmed').value = 'yes';
    confirm.disabled = true;
    dialog.close();
    form.requestSubmit(document.getElementById('review-request'));
  });
  window.addEventListener('pageshow', event => {
    if (event.persisted) {
      sending = false;
      invalidate();
    }
  });
})();
