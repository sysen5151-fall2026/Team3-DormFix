(() => {
  // Images never leave this browser until the user submits the local form.
  document.querySelectorAll('.photo-input').forEach(input => {
    const picker = input.closest('.photo-picker');
    const form = input.form;
    const status = picker.querySelector('.photo-status');
    const previews = picker.querySelector('.photo-previews');
    const clear = picker.querySelector('.clear-photos');
    const submitButtons = [...form.querySelectorAll('button:not([type="button"])')];
    let urls = [], revision = 0;
    function resetPreviews() {
      urls.forEach(url => URL.revokeObjectURL(url)); urls = [];
      previews.replaceChildren();
    }
    function busy(value) {
      input.dataset.busy = value ? 'yes' : '';
      submitButtons.forEach(button => button.disabled = value);
    }
    async function normalize(file) {
      if (!['image/jpeg','image/png'].includes(file.type) || file.size > 5*1024*1024 || !file.size)
        throw Error('Choose JPG or PNG images, each no larger than 5 MB. HEIC is not supported.');
      const sourceURL = URL.createObjectURL(file);
      try {
        const picture = new Image();
        await new Promise((resolve,reject) => {picture.onload=resolve; picture.onerror=()=>reject(Error('This image could not be opened.')); picture.src=sourceURL;});
        if (!picture.naturalWidth || !picture.naturalHeight || picture.naturalWidth*picture.naturalHeight>40000000)
          throw Error('This photo has too many pixels. Export a smaller JPG or PNG.');
        let scale=Math.min(1,1600/Math.max(picture.naturalWidth,picture.naturalHeight));
        let blob;
        for (let attempt=0;attempt<4;attempt++) {
          const canvas=document.createElement('canvas');
          canvas.width=Math.max(1,Math.round(picture.naturalWidth*scale));
          canvas.height=Math.max(1,Math.round(picture.naturalHeight*scale));
          canvas.getContext('2d').drawImage(picture,0,0,canvas.width,canvas.height);
          blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
          if (blob && blob.size<=5*1024*1024) break;
          scale*=0.8;
        }
        if (!blob || blob.size>5*1024*1024) throw Error('Please choose a smaller image.');
        return new File([blob],file.name.replace(/\.[^.]*$/,'').slice(0,100)+'.png',{type:'image/png'});
      } finally {URL.revokeObjectURL(sourceURL);}
    }
    clear.addEventListener('click', () => {
      revision++; input.value=''; input.setCustomValidity(''); resetPreviews(); busy(false);
      status.textContent='No photos selected.'; clear.hidden=true;
    });
    input.addEventListener('change', async () => {
      const current=++revision;
      const selected=Array.from(input.files || []);
      resetPreviews(); input.setCustomValidity(''); clear.hidden=!selected.length;
      if (!selected.length) {busy(false);status.textContent='';return;}
      busy(true);status.textContent='Preparing photos locally…';
      try {
        if (selected.length>3) throw Error('Choose at most 3 photos per upload.');
        const transfer=new DataTransfer();
        for (const file of selected) {
          const prepared=await normalize(file);
          if (current!==revision) return;
          transfer.items.add(prepared);
        }
        input.files=transfer.files;
        for (const file of Array.from(transfer.files)) {
          const url=URL.createObjectURL(file); urls.push(url);
          const image=document.createElement('img'); image.src=url; image.alt='Selected photo preview';
          previews.appendChild(image);
        }
        status.textContent=selected.length+' photo(s) ready. They will be saved when you submit.';
      } catch (error) {
        if (current!==revision) return;
        input.value='';resetPreviews();
        status.textContent=error.message+' Clear the selection to continue without photos.';
        input.setCustomValidity(error.message);
      } finally {if(current===revision) busy(false);}
    });
    form.addEventListener('submit', event => {
      if (input.dataset.busy==='yes') {event.preventDefault();status.textContent='Please wait for photo preparation to finish.';}
    });
  });
})();
