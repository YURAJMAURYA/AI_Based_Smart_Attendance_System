const API = ""; // same-origin, Flask serves both frontend and API

// ---------- Auth guard ----------
// The server already redirects "/" to /login if there's no teacher session,
// but that only covers the initial page load. This confirms the session is
// still valid (e.g. after it expires or is logged out in another tab) and
// keeps the header's name/logout control in sync.
(async function guardSession(){
  try{
    const res = await fetch(API + '/api/auth/session');
    const data = await res.json();
    if(!data.authenticated || data.user.role !== 'teacher'){
      window.location.href = '/login';
      return;
    }
    document.getElementById('teacherName').innerHTML = 'Signed in as <b>' + data.user.full_name + '</b>';
  }catch(e){ /* backend offline - checkBackend() below will surface this */ }
})();

document.getElementById('logoutBtn').addEventListener('click', async () => {
  await fetch(API + '/api/auth/logout', {method: 'POST'});
  window.location.href = '/login';
});

// ---------- Clock ----------
function tickClock(){
  const now = new Date();
  document.getElementById('clockTime').textContent = now.toLocaleTimeString('en-IN',{hour12:false});
  document.getElementById('clockDate').textContent = now.toLocaleDateString('en-IN',{day:'2-digit',month:'short',year:'numeric'});
}
tickClock(); setInterval(tickClock,1000);
document.getElementById('todayDate').textContent = new Date().toLocaleDateString('en-IN',{day:'2-digit',month:'long',year:'numeric'});

// ---------- Backend health check ----------
async function checkBackend(){
  const tag = document.getElementById('backendTag');
  try{
    const res = await fetch(API + '/api/roster');
    if(res.ok){
      tag.className = 'tag good';
      tag.innerHTML = '<span class="dot"></span> BACKEND ONLINE';
    }else throw new Error();
  }catch(e){
    tag.className = 'tag bad';
    tag.innerHTML = '<span class="dot"></span> BACKEND OFFLINE — run app.py';
  }
}
checkBackend();

// ---------- Tabs ----------
document.querySelectorAll('.tabbtn').forEach(btn=>{
  btn.addEventListener('click',()=>{
    document.querySelectorAll('.tabbtn').forEach(b=>b.classList.remove('active'));
    btn.classList.add('active');
    ['register','scan','log'].forEach(t=>{
      document.getElementById('tab-'+t).style.display = (t===btn.dataset.tab) ? (t==='log'?'block':'grid') : 'none';
    });
    if(btn.dataset.tab==='log') loadManifest();
    if(btn.dataset.tab==='register') loadRoster();
  });
});

// ---------- Camera helpers ----------
async function startCam(videoEl, placeholderEl, reticleEl, statusEl){
  try{
    const stream = await navigator.mediaDevices.getUserMedia({video:{facingMode:'user'}, audio:false});
    videoEl.srcObject = stream;
    videoEl.style.display='block';
    placeholderEl.style.display='none';
    if(reticleEl) reticleEl.style.display='block';
    statusEl.className='tag good'; statusEl.style.fontSize='9.5px';
    statusEl.innerHTML='LIVE';
    return stream;
  }catch(err){
    placeholderEl.innerHTML = '<span style="color:var(--red)">Camera access denied or unavailable.<br>('+err.message+')</span>';
    return null;
  }
}
function stopCam(stream, videoEl, placeholderEl, reticleEl, statusEl){
  if(stream) stream.getTracks().forEach(t=>t.stop());
  videoEl.style.display='none';
  placeholderEl.style.display='flex';
  if(reticleEl) reticleEl.style.display='none';
  statusEl.className='tag'; statusEl.style.fontSize='9.5px';
  statusEl.textContent='OFF';
}
function frameToBase64(videoEl, maxWidth=480){
  const scale = Math.min(1, maxWidth / videoEl.videoWidth);
  const c = document.createElement('canvas');
  c.width = videoEl.videoWidth * scale;
  c.height = videoEl.videoHeight * scale;
  c.getContext('2d').drawImage(videoEl, 0, 0, c.width, c.height);
  return {dataUrl: c.toDataURL('image/jpeg', 0.85), width: c.width, height: c.height};
}

// ---------- Register tab ----------
const regVideo=document.getElementById('regVideo'), regPlaceholder=document.getElementById('regPlaceholder'),
      regReticle=document.getElementById('regReticle'), regCamStatus=document.getElementById('regCamStatus'),
      regCamToggle=document.getElementById('regCamToggle'), regCapture=document.getElementById('regCapture'),
      regName=document.getElementById('regName'), shotCount=document.getElementById('shotCount'),
      regMessage=document.getElementById('regMessage');

let regStream=null, regOn=false, sessionShots=0;

regCamToggle.addEventListener('click', async ()=>{
  if(!regOn){
    const s = await startCam(regVideo, regPlaceholder, regReticle, regCamStatus);
    if(s){ regStream=s; regOn=true; regCamToggle.textContent='Stop Camera'; regCapture.disabled=false; }
  }else{
    stopCam(regStream, regVideo, regPlaceholder, regReticle, regCamStatus);
    regOn=false; regCamToggle.textContent='Start Camera'; regCapture.disabled=true;
  }
});

regCapture.addEventListener('click', async ()=>{
  const name = regName.value.trim();
  if(!name){ setMsg(regMessage, 'Enter a name first.', 'bad'); return; }

  const {dataUrl} = frameToBase64(regVideo);
  regCapture.disabled = true;
  try{
    const res = await fetch(API+'/api/register', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({name, image: dataUrl})
    });
    const data = await res.json();
    if(data.ok){
      sessionShots++;
      shotCount.textContent = sessionShots;
      setMsg(regMessage, data.message, 'ok');
    }else{
      setMsg(regMessage, data.error || data.message, 'bad');
    }
  }catch(e){
    setMsg(regMessage, 'Could not reach backend. Is app.py running?', 'bad');
  }
  regCapture.disabled = false;
  loadRoster();
});

function setMsg(el, text, kind){
  el.textContent = text;
  el.className = 'inline-msg ' + (kind||'');
}

async function loadRoster(){
  try{
    const res = await fetch(API+'/api/roster');
    const data = await res.json();
    const list = document.getElementById('rosterList');
    document.getElementById('rosterCount').textContent = data.roster.length;
    if(data.roster.length===0){
      list.innerHTML = '<div class="empty-note">No one registered yet.<br>Capture a few shots and save a name to add them.</div>';
      return;
    }
    list.innerHTML = data.roster.map(p=>`
      <div class="roster-item">
        <span class="roster-name">${p.name}</span>
        <span class="roster-shots">${p.shot_count} shots</span>
        <button class="roster-remove" data-name="${p.name}" title="Remove">&times;</button>
      </div>`).join('');
    list.querySelectorAll('.roster-remove').forEach(btn=>{
      btn.addEventListener('click', async ()=>{
        await fetch(API+'/api/roster/'+encodeURIComponent(btn.dataset.name), {method:'DELETE'});
        loadRoster();
      });
    });
  }catch(e){ /* backend offline, ignore */ }
}
loadRoster();

document.getElementById('runEncode').addEventListener('click', async ()=>{
  const el = document.getElementById('encodeMessage');
  setMsg(el, 'Encoding faces...', '');
  try{
    const res = await fetch(API+'/api/encode', {method:'POST'});
    const data = await res.json();
    if(data.ok){
      setMsg(el, `Done — ${data.num_encodings} encoding(s) across ${data.num_people} person(s).`, 'ok');
    }else{
      setMsg(el, data.log && data.log.length ? data.log[data.log.length-1] : 'Encoding failed — register at least one person first.', 'bad');
    }
  }catch(e){
    setMsg(el, 'Could not reach backend. Is app.py running?', 'bad');
  }
});

// ---------- Scan tab ----------
const scanVideo=document.getElementById('scanVideo'), scanPlaceholder=document.getElementById('scanPlaceholder'),
      scanCamStatus=document.getElementById('scanCamStatus'), scanCamToggle=document.getElementById('scanCamToggle'),
      scanToggleLoop=document.getElementById('scanToggleLoop'), scanCamFrame=document.getElementById('scanCamFrame'),
      overlayCanvas=document.getElementById('overlayCanvas'), scanMessage=document.getElementById('scanMessage');

let scanStream=null, scanOn=false, recognizing=false, recognizeTimer=null;
let statPresent=0, statUnknown=0, statLeftEarly=0;
let recentEntries=[];

scanCamToggle.addEventListener('click', async ()=>{
  if(!scanOn){
    const s = await startCam(scanVideo, scanPlaceholder, null, scanCamStatus);
    if(s){ scanStream=s; scanOn=true; scanCamToggle.textContent='Stop Camera'; scanToggleLoop.disabled=false; }
  }else{
    stopRecognizing();
    stopCam(scanStream, scanVideo, scanPlaceholder, null, scanCamStatus);
    scanOn=false; scanCamToggle.textContent='Start Camera'; scanToggleLoop.disabled=true;
  }
});

scanToggleLoop.addEventListener('click', ()=>{
  if(!recognizing) startRecognizing(); else stopRecognizing();
});

function startRecognizing(){
  recognizing = true;
  scanCamFrame.classList.add('scanning');
  scanToggleLoop.textContent = 'Stop Recognizing';
  setMsg(scanMessage, 'Recognizing...', '');
  recognizeLoop();
}
function stopRecognizing(){
  recognizing = false;
  scanCamFrame.classList.remove('scanning');
  scanToggleLoop.textContent = 'Start Recognizing';
  clearTimeout(recognizeTimer);
  clearOverlay();
}

async function recognizeLoop(){
  if(!recognizing) return;
  const {dataUrl, width, height} = frameToBase64(scanVideo, 480);
  overlayCanvas.width = scanVideo.clientWidth;
  overlayCanvas.height = scanVideo.clientHeight;

  try{
    const res = await fetch(API+'/api/recognize', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({image: dataUrl})
    });
    const data = await res.json();
    if(data.ok){
      drawOverlay(data.detections, width, height);
      handleDetections(data.detections);
      setMsg(scanMessage, `${data.detections.length} face(s) in frame.`, '');
    }else{
      setMsg(scanMessage, data.error || 'Recognition error.', 'bad');
    }
  }catch(e){
    setMsg(scanMessage, 'Could not reach backend.', 'bad');
  }

  recognizeTimer = setTimeout(recognizeLoop, 900);
}

function clearOverlay(){
  const ctx = overlayCanvas.getContext('2d');
  ctx.clearRect(0,0,overlayCanvas.width,overlayCanvas.height);
}

function drawOverlay(detections, frameW, frameH){
  const ctx = overlayCanvas.getContext('2d');
  ctx.clearRect(0,0,overlayCanvas.width,overlayCanvas.height);
  const scaleX = overlayCanvas.width / frameW;
  const scaleY = overlayCanvas.height / frameH;

  detections.forEach(d=>{
    const {top,right,bottom,left} = d.box;
    const x = left*scaleX, y = top*scaleY, w=(right-left)*scaleX, h=(bottom-top)*scaleY;
    const ok = d.name !== 'Unknown';
    ctx.strokeStyle = ok ? '#4FD1B8' : '#E8574A';
    ctx.lineWidth = 2;
    ctx.strokeRect(x,y,w,h);
    ctx.fillStyle = ok ? 'rgba(79,209,184,0.85)' : 'rgba(232,87,74,0.85)';
    ctx.fillRect(x, y+h-20, w, 20);
    ctx.fillStyle = '#0A0D1C';
    ctx.font = '600 12px Inter, sans-serif';
    ctx.fillText(d.name, x+5, y+h-6);
  });
}

function handleDetections(detections){
  const now = new Date().toLocaleTimeString('en-IN',{hour12:false});
  detections.forEach(d=>{
    if(d.marked_now){
      statPresent++;
      recentEntries.unshift({name:d.name, time:now, status:'ok', label:'Marked present'});
    }else if(d.returned_from_break){
      recentEntries.unshift({name:d.name, time:now, status:'back', label:'Back in frame'});
    }else if(d.name==='Unknown'){
      statUnknown++;
      recentEntries.unshift({name:'Unknown', time:now, status:'no', label:'Unrecognized'});
    }
  });
  recentEntries = recentEntries.slice(0,20);
  document.getElementById('statPresent').textContent = statPresent;
  document.getElementById('statUnknown').textContent = statUnknown;
  renderRecent();
}

function renderRecent(){
  const el = document.getElementById('recentScans');
  if(recentEntries.length===0){ el.innerHTML='<div class="empty-note">Scans will appear here once recognition is running.</div>'; return; }
  el.innerHTML = recentEntries.slice(0,8).map(e=>`
    <div class="log-entry">
      <span class="log-status ${e.status}"></span>
      <span class="log-name">${e.name}</span>
      <span class="log-time">${e.time}</span>
    </div>`).join('');
}

// ---------- Log tab ----------
let lastKnownStatus = {}; // name -> status, used to detect Left Early transitions for the scan-tab stat

async function loadManifest(){
  const el = document.getElementById('fullManifest');
  try{
    const res = await fetch(API+'/api/attendance/today');
    const data = await res.json();
    trackStatusTransitions(data.rows);
    if(data.rows.length===0){
      el.innerHTML = '<div class="empty-note">No attendance marked yet today.</div>';
      return;
    }
    el.innerHTML = data.rows.slice().reverse().map(r=>{
      const pillClass = r.status==='Left Early' ? 'leftearly' : 'present';
      const dotClass = r.status==='Left Early' ? 'left' : 'ok';
      return `
      <div class="log-entry">
        <span class="log-status ${dotClass}"></span>
        <span class="log-name">${r.name}</span>
        <span class="log-label">in ${r.time_in} &middot; last seen ${r.last_seen}</span>
        <span class="status-pill ${pillClass}">${r.status}</span>
      </div>`;
    }).join('');
  }catch(e){
    el.innerHTML = '<div class="empty-note">Could not reach backend.</div>';
  }
}

// Keeps the scan-tab "Left early" stat in sync even when it isn't the
// active tab, by diffing each poll against the previously seen statuses.
function trackStatusTransitions(rows){
  let leftEarlyCount = 0;
  rows.forEach(r=>{
    if(r.status==='Left Early') leftEarlyCount++;
    const prev = lastKnownStatus[r.name];
    if(prev && prev!==r.status){
      const now = new Date().toLocaleTimeString('en-IN',{hour12:false});
      if(r.status==='Left Early'){
        recentEntries.unshift({name:r.name, time:now, status:'left', label:'Left early'});
      }else if(prev==='Left Early' && r.status==='Present'){
        recentEntries.unshift({name:r.name, time:now, status:'back', label:'Back in frame'});
      }
      renderRecent();
    }
    lastKnownStatus[r.name] = r.status;
  });
  statLeftEarly = leftEarlyCount;
  document.getElementById('statLeftEarly').textContent = statLeftEarly;
}

// Poll the manifest periodically (independent of the recognize loop) so
// "Left Early" flags surface even when no one is currently in frame.
setInterval(()=>{ loadManifest(); }, 20000);

document.getElementById('exportCsv').addEventListener('click', ()=>{
  window.location.href = API+'/api/attendance/export';
});
