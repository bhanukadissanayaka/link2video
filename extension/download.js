const $ = id => document.getElementById(id);
const HISTORY_LIMIT = 20;
let port = null, busy = false, ready = false, modern = false, current = null;

// Preferences and the recent list stay in this browser. Storage can be blocked, so never rely on it.
function load(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
}
function store(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* keep working without it */ }
}

function sizeText(bytes) {
  if (!Number.isFinite(bytes)) return '–';
  if (bytes >= 1024 ** 3) return (bytes / 1024 ** 3).toFixed(2) + ' GB';
  if (bytes >= 1024 ** 2) return (bytes / 1024 ** 2).toFixed(1) + ' MB';
  return Math.round(bytes / 1024) + ' KB';
}
function timeText(seconds) {
  if (!Number.isFinite(seconds)) return '–';
  const s = Math.round(seconds), h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  const tail = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${tail}` : `${m}:${tail}`;
}
function setStatus(text) {
  if ($('status').textContent !== text) $('status').textContent = text;
}

function setBusy(value) {
  busy = value;
  $('download').disabled = value || !ready;
  $('cancel').hidden = !value;
  $('url').disabled = value;
  $('mode').disabled = value;
  $('quality').disabled = value || $('mode').value === 'audio';
  $('reconnect').disabled = value;
  $('panel').hidden = !value;
  for (const button of document.querySelectorAll('#items button')) button.disabled = value || !ready;
}
function resetPanel() {
  $('title').textContent = '';
  $('progress').value = 0;
  $('percent').textContent = '0%';
  for (const id of ['speed', 'size', 'eta']) $(id).textContent = '–';
}
function showProgress(msg) {
  const info = msg.info;
  if (msg.title) $('title').textContent = msg.title;
  if (info && info.stage !== 'processing' && !info.known) {
    $('progress').removeAttribute('value');
    $('percent').textContent = '';
  } else {
    $('progress').value = msg.percent;
    $('percent').textContent = Math.floor(msg.percent) + '%';
  }
  if (!info) { setStatus(msg.text); return; }
  if (info.stage === 'processing') {
    setStatus('Processing audio/video…');
    $('speed').textContent = $('eta').textContent = '–';
    return;
  }
  setStatus(info.stage === 'file' ? 'Downloading…' : `Downloading ${info.stage}…`);
  $('speed').textContent = info.speed ? sizeText(info.speed) + '/s' : '–';
  $('size').textContent = sizeText(info.downloaded) + (info.total ? ' of ' + sizeText(info.total) : '');
  $('eta').textContent = timeText(info.eta ?? NaN);
}

function setHelper(msg) {
  modern = Array.isArray(msg.qualities);
  $('update').hidden = modern;
  for (const option of document.querySelectorAll('#quality [data-new]')) {
    option.hidden = option.disabled = !modern;
  }
  const saved = $('quality').querySelector(`option[value="${Number(load('quality', 720))}"]`);
  $('quality').value = saved && !saved.disabled ? saved.value : '720';
}

function addButton(parent, text, action) {
  const button = document.createElement('button');
  button.className = 'secondary';
  button.textContent = text;
  button.disabled = busy || !ready;
  button.addEventListener('click', action);
  parent.append(button);
}
function renderHistory() {
  const items = load('history', []);
  $('history').hidden = !items.length;
  $('items').replaceChildren(...items.map(item => {
    const row = document.createElement('li');
    const name = document.createElement('div');
    name.className = 'name';
    name.textContent = item.title;
    const when = document.createElement('div');
    when.className = 'when';
    when.textContent = `${item.mode === 'audio' ? 'MP3' : item.quality + 'p preferred'} · ${new Date(item.time).toLocaleString()}`;
    row.append(name, when);
    if (modern && item.file) addButton(row, 'Show in folder', () => port?.postMessage({action: 'showFile', file: item.file}));
    addButton(row, 'Use link again', () => {
      $('url').value = item.url;
      $('url').focus();
      window.scrollTo({top: 0});
    });
    return row;
  }));
}
function remember(msg) {
  const file = msg.files?.[0];
  if (!file || !current) return;
  const title = msg.title || file.split(/[\\/]/).pop();
  store('history', [{title, file, ...current, time: Date.now()}, ...load('history', [])].slice(0, HISTORY_LIMIT));
}

function onMessage(msg) {
  if (msg.type === 'ready') {
    ready = true;
    $('setup').hidden = true;
    $('connection').textContent = '● Ready to download';
    setStatus('Paste a video link to start. Keep this tab open while downloading.');
    $('detail').textContent = '';
    $('destination').textContent = msg.downloads;
    $('folder').disabled = false;
    setHelper(msg);
    setBusy(false);
    renderHistory();
  } else if (msg.type === 'progress') {
    showProgress(msg);
  } else if (msg.type === 'notice') {
    $('detail').textContent = msg.text;
  } else if (msg.type === 'done') {
    remember(msg);
    setBusy(false);
    setStatus('✓ ' + msg.text);
    $('detail').textContent = (msg.files || []).join('\n');
    renderHistory();
  } else if (msg.type === 'error') {
    setBusy(false);
    setStatus('Download failed.');
    $('detail').textContent = msg.text;
  } else if (msg.type === 'cancelled') {
    setBusy(false);
    setStatus(msg.text);
  }
}
function connect() {
  if (port) { port.onDisconnect.removeListener(disconnected); port.disconnect(); }
  ready = false; setBusy(false); $('folder').disabled = true;
  $('connection').textContent = 'Checking connection…';
  port = chrome.runtime.connectNative('com.link2video.downloader');
  port.onMessage.addListener(onMessage);
  port.onDisconnect.addListener(disconnected);
  port.postMessage({action: 'ping'});
}
function disconnected() {
  const reason = chrome.runtime.lastError?.message || 'Connection closed.';
  port = null; ready = false;
  setBusy(false);
  $('folder').disabled = true;
  $('connection').textContent = 'Helper unavailable';
  $('setup').hidden = false;
  $('update').hidden = true;
  setStatus('Complete the setup steps above, then click Check connection.');
  $('detail').textContent = `Extension ID: ${chrome.runtime.id}\n${reason}\nIf a download was running, it was interrupted.`;
}

$('download').addEventListener('click', () => {
  if (!port || !ready || busy) return;
  let u;
  try { u = new URL($('url').value.trim()); } catch { setStatus('Paste a full video link first.'); return; }
  if (u.protocol !== 'https:') { setStatus('Use an HTTPS video link.'); return; }
  current = {url: u.href, mode: $('mode').value, quality: Number($('quality').value)};
  resetPanel();
  setBusy(true);
  $('detail').textContent = '';
  setStatus('Starting…');
  port.postMessage({action: 'download', ...current});
});
$('url').addEventListener('keydown', event => { if (event.key === 'Enter') $('download').click(); });
$('cancel').addEventListener('click', () => { port?.postMessage({action: 'cancel'}); setStatus('Cancelling…'); });
$('folder').addEventListener('click', () => port?.postMessage({action: 'openFolder'}));
$('reconnect').addEventListener('click', connect);
$('setup-check').addEventListener('click', connect);
$('clear').addEventListener('click', () => { store('history', []); renderHistory(); });
$('quality').addEventListener('change', () => store('quality', Number($('quality').value)));
$('mode').addEventListener('change', () => { store('mode', $('mode').value); setBusy(busy); });
window.addEventListener('beforeunload', event => { if (busy) { event.preventDefault(); event.returnValue = ''; } });

if (chrome.runtime.id !== 'dmdkaclllaccjjakmoekdfmagjllcpad') {
  $('dev-help').hidden = false;
  $('dev-help').textContent = 'Developer test copy: the automatic installer connects the Store edition. To connect this unpacked copy, run PowerShell in the helper folder: powershell -NoProfile -ExecutionPolicy Bypass -File .\\setup.ps1 -ExtensionId ' + chrome.runtime.id;
}
$('url').value = new URL(location.href).searchParams.get('url') || '';
$('mode').value = load('mode', 'video') === 'audio' ? 'audio' : 'video';
renderHistory();
connect();
