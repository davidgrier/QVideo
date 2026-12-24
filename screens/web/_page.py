'''The web page that :class:`~QVideo.screens.web.QWebScreen` serves.

One self-contained page: no framework and nothing to install.  It opens a
WebSocket to ``/ws``, draws each frame on a canvas that fits the window, and
reconnects when the server goes away, and stops when the instrument has
unpaired it.  A frame that arrives while the
previous one is being decoded replaces it, so a slow tablet shows the newest
frame and never falls behind.  Tapping the page shows or hides the readout.
A Full screen button hides the browser's own bars where the browser allows
it, and the page asks the device not to sleep while it is open (a browser
allows that only on a secure page, https).

When the server describes camera properties (a ``hello`` message) the page
offers a Controls panel: a control for each property, which works once the
operator has allowed it.  The server decides everything; the page only asks.

Marks that the server sends are drawn on a canvas of their own over the video.
If the page has control and the server wants touches, a finger drags the mark
under it: the page shows at once, with a ring, where the finger wants it, and
the mark itself is where the server says that it is.  A finger that begins
beside the marks draws a box, and two fingers on the marks of a group turn it.
'''

__all__ = ['PAGE', 'DENIED', 'EXPIRED']

PAGE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1,
      viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<title>QVideo</title>
<style>
  html, body { margin: 0; height: 100%; background: #000; overflow: hidden; }
  canvas { position: fixed; inset: 0; width: 100%; height: 100%;
           object-fit: contain; background: #000; }
  #marks { background: none; touch-action: none;
           -webkit-user-select: none; user-select: none;
           -webkit-touch-callout: none; }
  #hud { position: fixed; left: 8px; top: 6px; padding: 2px 6px;
         font: 13px/1.4 -apple-system, system-ui, sans-serif; color: #ddd;
         background: rgba(0, 0, 0, .55); border-radius: 4px;
         pointer-events: none; }
  button, select, input { font: 15px -apple-system, system-ui, sans-serif; }
  #gear, #full { position: fixed; top: 6px; padding: 8px 12px; border: 0;
                 border-radius: 6px; color: #ddd;
                 background: rgba(0, 0, 0, .55); }
  #gear { right: 8px; }
  #full { right: 100px; }
  #full[hidden] { display: none; }
  #panel { position: fixed; right: 8px; top: 48px; width: min(22em, 90vw);
           max-height: calc(100vh - 64px); overflow: auto; padding: 10px;
           box-sizing: border-box; border-radius: 8px; color: #ddd;
           background: rgba(0, 0, 0, .78);
           font: 14px/1.4 -apple-system, system-ui, sans-serif; }
  #panel[hidden], #gear[hidden] { display: none; }
  #status { margin-bottom: 8px; }
  #ask { min-height: 44px; width: 100%; margin-bottom: 10px; border: 0;
         border-radius: 6px; color: #fff; background: #57068c; }
  #ask:disabled { opacity: .5; }
  .row { margin: 10px 0; }
  .row label { display: flex; justify-content: space-between; }
  .row input[type=range], .row select { width: 100%; min-height: 32px; }
  .row input:disabled, .row select:disabled { opacity: .45; }
</style>
</head>
<body>
<canvas id="view" width="16" height="16"></canvas>
<canvas id="marks"></canvas>
<div id="hud">connecting...</div>
<button id="full" hidden>Full screen</button>
<button id="gear" hidden>Controls</button>
<div id="panel" hidden>
  <div id="status"></div>
  <button id="ask"></button>
  <div id="rows"></div>
</div>
<script>
'use strict';
const canvas = document.getElementById('view');
const ctx = canvas.getContext('2d');
const hud = document.getElementById('hud');
let socket = null;
let pending = null;      // the newest message that has not been drawn
let drawing = false;
let shown = 0;           // frames drawn in the last second
let rate = 0;
let head = null;         // header of the frame on the canvas
let state = 'connecting...';

function readout() {
  if (head === null || state !== 'live') {
    hud.textContent = state;
    return;
  }
  hud.textContent = '#' + head.index + '   ' + head.width + ' x ' +
                    head.height + '   ' + rate + ' frames/s';
}

// Retry, unless the server no longer knows this browser (it restarted, or
// the code was changed): then only a new scan helps.
async function retry() {
  try {
    const reply = await fetch('/session', { cache: 'no-store' });
    if (reply.status === 401) {
      state = 'not paired: scan the code on the instrument';
      readout();
      return;
    }
  } catch (error) {
    // the server is not there yet: try again
  }
  connect();
}

function connect() {
  if (socket !== null && socket.readyState <= 1) return;   // already open
  const scheme = location.protocol === 'https:' ? 'wss://' : 'ws://';
  socket = new WebSocket(scheme + location.host + '/ws');
  socket.binaryType = 'arraybuffer';
  socket.onopen = () => { state = 'live'; readout(); };
  socket.onclose = (event) => {
    ctl = { state: 'none', available: false, reason: 'not connected' };
    letGo();
    updatePanel();
    if (event.code === 4401) {          // the instrument unpaired this page
      state = 'disconnected: scan the code on the instrument again';
      readout();
      return;
    }
    state = 'waiting for the server...';
    readout();
    setTimeout(retry, 1000);
  };
  socket.onerror = () => socket.close();
  socket.onmessage = (event) => {
    if (typeof event.data === 'string') {       // a note from the server
      try { note(JSON.parse(event.data)); } catch (error) { /* ignore */ }
      return;
    }
    pending = event.data;
    if (!drawing) draw();
  };
}

// A message is a 4 byte header length (big endian), the header (JSON), and
// the frame (JPEG).  Anything drawn over the frame belongs in the header, so
// that it is drawn on the frame that it describes.
async function draw() {
  drawing = true;
  while (pending !== null) {
    const data = pending;
    pending = null;
    const n = new DataView(data).getUint32(0);
    const text = new TextDecoder().decode(new Uint8Array(data, 4, n));
    const blob = new Blob([new Uint8Array(data, 4 + n)],
                          { type: 'image/jpeg' });
    try {
      const bitmap = await createImageBitmap(blob);
      if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
        canvas.width = bitmap.width;
        canvas.height = bitmap.height;
      }
      ctx.drawImage(bitmap, 0, 0);
      bitmap.close();
      const before = head;
      head = JSON.parse(text);
      shown += 1;
      if (before === null || before.width !== head.width ||
          before.height !== head.height) drawMarks();
    } catch (error) {
      // a frame that cannot be decoded is skipped
    }
  }
  drawing = false;
  readout();
}

// ---- Controls -----------------------------------------------------------
// The server sends the properties and what each allows ('hello'), who may
// change them ('control') and their values ('values').  The page asks; the
// server checks every value again and the operator decides who may set.

const panel = document.getElementById('panel');
const gear = document.getElementById('gear');
const statusText = document.getElementById('status');
const ask = document.getElementById('ask');
const rows = document.getElementById('rows');
let controls = [];
let ctl = { state: 'none', available: false, reason: '' };
const widgets = {};      // name -> { entry, input, out }
let busy = null;         // the property that a finger is moving
const SEND_EVERY = 100;  // ms between values sent while a slider moves
const lastSent = {};
const timers = {};

function send(message) {
  if (socket !== null && socket.readyState === 1) {
    socket.send(JSON.stringify(message));
  }
}

// The camera is gone: no more frames will come, and the last one stays.
function lost(reason) {
  state = 'camera lost: ' + reason;
  readout();
}

function note(message) {
  if (message.type === 'hello') {
    controls = message.controls;
    touch = message.touch || '';
    ctl = { state: message.state, available: message.available,
            reason: message.reason };
    buildPanel();
    if (message.lost) lost(message.lost);
  } else if (message.type === 'lost') {
    lost(message.reason);
  } else if (message.type === 'control') {
    ctl = { state: message.state, available: message.available,
            reason: message.reason };
    if (ctl.state !== 'granted') letGo();
    if (touch) panel.hidden = ctl.state === 'granted';
    updatePanel();
  } else if (message.type === 'marks') {
    marks = message.marks;
    drawMarks();
  } else if (message.type === 'values') {
    for (const name in message.values) showValue(name, message.values[name]);
  }
}

function fmt(value, entry) {
  let text = String(value);
  if (typeof value === 'number') {
    text = Number.isInteger(value)
        ? String(value) : String(parseFloat(value.toPrecision(4)));
  }
  if (entry && entry.unit && typeof value === 'number') {
    text += ' ' + entry.unit;
  }
  return text;
}

// A slider that spans three decades or more is logarithmic.
function isLog(entry) {
  return entry.min > 0 && entry.max / entry.min >= 1000;
}

function toPosition(entry, value) {
  if (isLog(entry)) {
    return 1000 * Math.log(value / entry.min) /
           Math.log(entry.max / entry.min);
  }
  return value;
}

function fromPosition(entry, position) {
  let value = position;
  if (isLog(entry)) {
    value = entry.min * Math.pow(entry.max / entry.min, position / 1000);
  }
  return entry.type === 'int' ? Math.round(value) : value;
}

function makeInput(entry) {
  let input;
  if (entry.type === 'bool') {
    input = document.createElement('input');
    input.type = 'checkbox';
  } else if (entry.type === 'list') {
    input = document.createElement('select');
    for (const choice of entry.choices) {
      const option = document.createElement('option');
      option.textContent = choice;
      input.appendChild(option);
    }
  } else {
    input = document.createElement('input');
    if ('min' in entry && 'max' in entry) {
      input.type = 'range';
      if (isLog(entry)) {
        input.min = 0; input.max = 1000; input.step = 1;
      } else {
        input.min = entry.min; input.max = entry.max;
        input.step = entry.step ||
            (entry.type === 'int' ? 1 : (entry.max - entry.min) / 1000);
      }
    } else {
      input.type = 'number';
      if (entry.step) input.step = entry.step;
    }
  }
  return input;
}

function readInput(entry, input) {
  if (entry.type === 'bool') return input.checked;
  if (entry.type === 'list') return input.value;
  if (input.type === 'range') return fromPosition(entry, Number(input.value));
  return Number(input.value);
}

function writeInput(entry, input, value) {
  if (entry.type === 'bool') input.checked = Boolean(value);
  else if (entry.type === 'list') input.value = value;
  else if (input.type === 'range') input.value = toPosition(entry, value);
  else input.value = value;
}

function sendSet(name, value, now) {
  const wait = SEND_EVERY - (performance.now() - (lastSent[name] || 0));
  if (now || wait <= 0) {
    clearTimeout(timers[name]); delete timers[name];
    lastSent[name] = performance.now();
    send({ type: 'set', name: name, value: value });
  } else if (!(name in timers)) {         // the newest value goes out later
    timers[name] = setTimeout(() => {
      delete timers[name];
      const w = widgets[name];
      sendSet(name, readInput(w.entry, w.input), true);
    }, wait);
  }
}

function buildPanel() {
  rows.textContent = '';
  for (const key in widgets) delete widgets[key];
  for (const entry of controls) {
    const row = document.createElement('div');
    row.className = 'row';
    const label = document.createElement('label');
    const title = document.createElement('span');
    title.textContent = entry.label || entry.name;
    const out = document.createElement('span');
    label.append(title, out);
    const input = makeInput(entry);
    input.setAttribute('aria-label', entry.label || entry.name);
    input.addEventListener('pointerdown', () => { busy = entry.name; });
    input.addEventListener('input', () => {
      const value = readInput(entry, input);
      out.textContent = fmt(value, entry);
      sendSet(entry.name, value, entry.type !== 'int' && entry.type !== 'float'
                                 || input.type === 'number');
    });
    input.addEventListener('change', () => {
      busy = null;
      sendSet(entry.name, readInput(entry, input), true);
    });
    row.append(label, input);
    rows.appendChild(row);
    widgets[entry.name] = { entry: entry, input: input, out: out };
    showValue(entry.name, entry.value);
  }
  gear.hidden = controls.length === 0 && !touch;
  if (touch) panel.hidden = ctl.state === 'granted';    // ask at once
  updatePanel();
}

function showValue(name, value) {
  const w = widgets[name];
  if (!w || busy === name) return;
  writeInput(w.entry, w.input, value);
  w.out.textContent = fmt(value, w.entry);
}

const STATUS = {
  none: 'View only.',
  requested: 'Waiting for the operator to allow it...',
  granted: 'You have control.',
  denied: 'The operator said no.',
  revoked: 'The operator took control back.'
};

function updatePanel() {
  if (!ctl.available) {
    const reason = ctl.reason || 'not available';
    statusText.textContent = 'View only: ' + reason + '.';
    ask.hidden = true;
  } else {
    statusText.textContent = STATUS[ctl.state] || STATUS.none;
    if (touch && ctl.state === 'granted') {
      statusText.textContent += '  You can ' + touch + '.';
    }
    ask.hidden = false;
    ask.disabled = ctl.state === 'requested';
    ask.textContent = ctl.state === 'granted' ? 'Release control'
                                              : 'Ask to control';
  }
  const live = ctl.available && ctl.state === 'granted';
  for (const name in widgets) {
    widgets[name].input.disabled = !(live && widgets[name].entry.writable);
  }
}

ask.addEventListener('click', () => {
  if (ctl.state === 'granted') {
    send({ type: 'release' });
    ctl.state = 'none';
    updatePanel();
  } else {
    send({ type: 'request' });
  }
});
gear.addEventListener('click', () => { panel.hidden = !panel.hidden; });

// ---- Marks and touch ------------------------------------------------------
// A mark is a circle at a place in the frame.  Its size is in pixels of the
// page, so that a finger can find it.

const layer = document.getElementById('marks');
const pen = layer.getContext('2d');
const REACH = 28;        // px: how far from a mark a finger still finds it
const SLOP = 8;          // px that a finger moves before it drags
const DOUBLE = 350;      // ms between the two taps of a double tap
const HOLD = 600;        // ms that a finger rests on a mark to hold it
const MOVE_EVERY = 33;   // ms between the places sent while a finger drags
let touch = '';          // what the fingers can do, or nothing
let marks = [];
const fingers = new Map();      // pointer -> what that finger does
let lastTap = null;

function active() {
  return Boolean(touch) && ctl.available && ctl.state === 'granted';
}

// Where the frame is on the canvas: it is as large as fits, in the middle.
// The canvas is measured, because the size of the window is not that of the
// page in a browser that lays the page out behind its toolbar (Safari).
function place() {
  const w = head ? head.width : 1, h = head ? head.height : 1;
  const wide = layer.clientWidth, high = layer.clientHeight;
  const scale = Math.min(wide / w, high / h);
  return { scale: scale, x: (wide - w * scale) / 2,
           y: (high - h * scale) / 2 };
}

// Where a finger is on the canvas.
function spot(event) {
  const box = layer.getBoundingClientRect();
  return { x: event.clientX - box.left, y: event.clientY - box.top };
}

function toFrame(event) {
  const p = place(), at = spot(event);
  return { x: (at.x - p.x) / p.scale, y: (at.y - p.y) / p.scale };
}

function ring(x, y, r) {
  pen.beginPath();
  pen.arc(x, y, r, 0, 2 * Math.PI);
}

function drawMarks() {
  const dpr = devicePixelRatio || 1;
  const w = Math.round(layer.clientWidth * dpr);
  const h = Math.round(layer.clientHeight * dpr);
  if (layer.width !== w || layer.height !== h) {
    layer.width = w;
    layer.height = h;
  }
  pen.setTransform(dpr, 0, 0, dpr, 0, 0);
  pen.clearRect(0, 0, layer.clientWidth, layer.clientHeight);
  if (head === null) return;
  const p = place();
  pen.lineWidth = 2.5;
  for (const m of marks) {
    ring(p.x + m.x * p.scale, p.y + m.y * p.scale, m.r);
    pen.strokeStyle = pen.fillStyle = m.color;
    pen.globalAlpha = .2;
    pen.fill();
    pen.globalAlpha = 1;
    pen.stroke();
  }
  pen.strokeStyle = '#fff';             // where the fingers want them
  for (const f of fingers.values()) {
    if (!f.holding || f.dragging) continue;
    const m = marks.find((other) => other.id === f.mark.id);
    if (!m) continue;
    ring(p.x + m.x * p.scale, p.y + m.y * p.scale, 44);  // around the finger
    pen.stroke();
  }
  pen.setLineDash([4, 4]);
  for (const f of fingers.values()) {
    if (!f.dragging) continue;
    if (f.grip && f !== f.grip.fingers[0]) continue;    // drawn already
    if (!f.mark) {
      const box = boxOf(f);
      pen.strokeRect(p.x + box.x0 * p.scale, p.y + box.y0 * p.scale,
                     (box.x1 - box.x0) * p.scale,
                     (box.y1 - box.y0) * p.scale);
      for (const m of enclosed(box)) {
        ring(p.x + m.x * p.scale, p.y + m.y * p.scale, m.r + 4);
        pen.stroke();
      }
      continue;
    }
    for (const m of goals(f.grip)) {
      ring(p.x + m.x * p.scale, p.y + m.y * p.scale, m.r + 4);
      pen.stroke();
    }
  }
  pen.setLineDash([]);
}

function boxOf(f) {
  return { x0: Math.min(f.from.x, f.at.x), x1: Math.max(f.from.x, f.at.x),
           y0: Math.min(f.from.y, f.at.y), y1: Math.max(f.from.y, f.at.y) };
}

// The marks in a box that can be dragged: a group is in it as a whole.
function enclosed(box) {
  const out = new Set(marks.filter(
    (m) => m.fixed || m.x < box.x0 || m.x > box.x1 ||
           m.y < box.y0 || m.y > box.y1).map((m) => m.group));
  return marks.filter((m) => !out.has(m.group));
}

// A grip is the marks of one group and the fingers, one or two, that drag
// them.  The marks move with one finger, and move and turn with two.

function middle(points) {
  return { x: points.reduce((sum, q) => sum + q.x, 0) / points.length,
           y: points.reduce((sum, q) => sum + q.y, 0) / points.length };
}

// Where the fingers want the marks of a grip.
function goals(grip) {
  const before = grip.fingers.map((f) => f.anchor);
  const now = grip.fingers.map((f) => f.at);
  let turn = 0;
  if (now.length === 2) {
    const a = { x: before[1].x - before[0].x, y: before[1].y - before[0].y };
    const b = { x: now[1].x - now[0].x, y: now[1].y - now[0].y };
    turn = Math.atan2(a.x * b.y - a.y * b.x, a.x * b.x + a.y * b.y);
  }
  const c = Math.cos(turn), s = Math.sin(turn);
  const from = middle(before), to = middle(now);
  return grip.marks.map((m) => ({
    x: to.x + c * (m.x - from.x) - s * (m.y - from.y),
    y: to.y + s * (m.x - from.x) + c * (m.y - from.y), r: m.r }));
}

// Go on from here, when a finger joins or leaves.
function regrip(grip) {
  grip.marks = goals(grip);
  for (const f of grip.fingers) f.anchor = f.at;
}

// The other finger that is on the group of a mark.
function partner(f) {
  const ids = new Set(together(f.mark).map((m) => m.id));
  return Array.from(fingers.values()).find(
    (g) => g !== f && g.mark && !g.holding && ids.has(g.mark.id));
}

function take(f) {
  const other = partner(f), held = together(f.mark);
  let grip = other && other.grip;
  if (grip) {
    if (held.length < 2 || grip.fingers.length > 1) return;
    regrip(grip);
  } else {
    grip = { marks: held, fingers: [] };
  }
  f.anchor = f.from;
  f.grip = grip;
  f.dragging = true;
  grip.fingers.push(f);
  sendTouch('start', f.number, f.mark, f.from);
}

function together(mark) {
  const now = marks.find((m) => m.id === mark.id) || mark;
  return marks.filter((m) => m.group === now.group);
}

// The mark nearest to a finger, if one is within its reach.
function markAt(event) {
  const p = place(), at = spot(event);
  let best = null, least = Infinity;
  for (const m of marks) {
    const d = Math.hypot(p.x + m.x * p.scale - at.x,
                         p.y + m.y * p.scale - at.y);
    if (d < least && d <= Math.max(REACH, m.r)) { best = m; least = d; }
  }
  return best;
}

function sendTouch(kind, finger, mark, at) {
  send({ type: 'touch', kind: kind, finger: finger,
         mark: mark ? mark.id : null, x: at.x, y: at.y });
}

function letGo() {
  for (const f of fingers.values()) {
    clearTimeout(f.timer);
    clearTimeout(f.resting);
  }
  fingers.clear();
  lastTap = null;
  drawMarks();
}

function finger(event) {
  // The page numbers its fingers: a browser may use any number.
  let n = 0;
  const used = new Set(Array.from(fingers.values(), (f) => f.number));
  while (used.has(n)) n += 1;
  const mark = markAt(event), at = toFrame(event);
  return { number: n, mark: mark, from: at, at: at,
           grip: null, anchor: at, px: event.clientX, py: event.clientY,
           moved: false, dragging: false, holding: false,
           sent: 0, timer: null, resting: null };
}

function sendMove(f) {
  f.timer = null;
  f.sent = performance.now();
  sendTouch('move', f.number, f.mark, f.at);
}

layer.addEventListener('pointerdown', (event) => {
  if (!active() || event.button !== 0) return;
  event.preventDefault();
  layer.setPointerCapture(event.pointerId);
  const f = finger(event);
  fingers.set(event.pointerId, f);
  if (!f.mark || f.mark.fixed || together(f.mark).length < 2) return;
  const other = partner(f);
  if (other) {                  // two fingers on a group: both drag, at once
    for (const g of [other, f]) {
      clearTimeout(g.resting);
      g.moved = true;
      if (!g.dragging) take(g);
    }
  } else {
    f.resting = setTimeout(() => {
      f.holding = true;
      sendTouch('hold', f.number, f.mark, f.at);
      drawMarks();
    }, HOLD);
  }
});

// A finger that rests would select text or open a menu.
layer.addEventListener('touchstart', (event) => {
  if (active()) event.preventDefault();
}, { passive: false });
layer.addEventListener('contextmenu', (event) => event.preventDefault());

layer.addEventListener('pointermove', (event) => {
  const f = fingers.get(event.pointerId);
  if (!f) return;
  f.at = toFrame(event);
  if (!f.moved && Math.hypot(event.clientX - f.px,
                             event.clientY - f.py) > SLOP) {
    f.moved = true;
    clearTimeout(f.resting);
    if (!f.mark) {
      f.dragging = true;
      sendTouch('start', f.number, null, f.from);
    } else if (!f.mark.fixed) {
      take(f);
    }
  }
  if (!f.dragging) return;
  drawMarks();
  const wait = MOVE_EVERY - (performance.now() - f.sent);
  if (wait <= 0) {
    clearTimeout(f.timer);
    sendMove(f);
  } else if (f.timer === null) {
    f.timer = setTimeout(() => sendMove(f), wait);
  }
});

function lift(event) {
  const f = fingers.get(event.pointerId);
  if (!f) return;
  if (f.grip) {
    regrip(f.grip);
    f.grip.fingers = f.grip.fingers.filter((g) => g !== f);
  }
  fingers.delete(event.pointerId);
  clearTimeout(f.timer);
  clearTimeout(f.resting);
  if (f.dragging || f.holding) drawMarks();
  if (f.dragging) {
    // a box is not finished if the browser took the finger away
    if (f.mark || event.type === 'pointerup') {
      sendTouch('end', f.number, f.mark, f.at);
    }
  } else if (!f.moved && !f.holding && event.type === 'pointerup') {
    const now = performance.now(), last = lastTap;
    lastTap = { time: now, x: f.px, y: f.py };
    if (last && now - last.time < DOUBLE &&
        Math.hypot(f.px - last.x, f.py - last.y) < REACH) {
      lastTap = null;
      sendTouch('double', f.number, f.mark, f.from);
    }
  }
}
layer.addEventListener('pointerup', lift);
layer.addEventListener('pointercancel', lift);
addEventListener('resize', drawMarks);

// ---- Full screen and wake lock -------------------------------------------
// Both are requests that a browser may refuse; the page works without them.
const full = document.getElementById('full');
const root = document.documentElement;
const canFull = Boolean(root.requestFullscreen ||
                        root.webkitRequestFullscreen);
function isFull() {
  return Boolean(document.fullscreenElement ||
                 document.webkitFullscreenElement);
}
function showFull() {
  full.hidden = !canFull;
  full.textContent = isFull() ? 'Exit full screen' : 'Full screen';
}
full.addEventListener('click', () => {
  try {
    if (isFull()) {
      (document.exitFullscreen || document.webkitExitFullscreen)
          .call(document);
    } else {
      (root.requestFullscreen || root.webkitRequestFullscreen).call(root);
    }
  } catch (error) { /* refused */ }
});
document.addEventListener('fullscreenchange', showFull);
document.addEventListener('webkitfullscreenchange', showFull);
showFull();

let lock = null;
async function keepAwake() {
  if (!('wakeLock' in navigator) || document.hidden || lock !== null) return;
  try {
    lock = await navigator.wakeLock.request('screen');
    lock.addEventListener('release', () => { lock = null; });
  } catch (error) {
    lock = null;                  // not allowed here (it needs https)
  }
}

setInterval(() => { rate = shown; shown = 0; readout(); }, 1000);
document.addEventListener('click', (event) => {
  if (event.target.closest('#panel, #gear, #full') || active()) return;
  hud.style.display = hud.style.display === 'none' ? '' : 'none';
});
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) keepAwake();
  if (!document.hidden && (socket === null || socket.readyState > 1)) {
    connect();
  }
});
connect();
keepAwake();
</script>
</body>
</html>
'''

_STYLE = '''<style>
  body { margin: 0; min-height: 100vh; display: flex; align-items: center;
         justify-content: center; background: #000; color: #ddd;
         font: 18px/1.5 -apple-system, system-ui, sans-serif; }
  main { max-width: 22em; padding: 24px; text-align: center; }
</style>'''

_HEAD = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
         '<meta name="viewport" content="width=device-width, '
         'initial-scale=1"><title>QVideo</title>' + _STYLE + '</head>')

#: What a browser sees before it is paired.
DENIED = (_HEAD + '<body><main><p>This video is private.</p>'
          "<p>Scan the QR code on the instrument with this device's "
          'camera.</p></main></body></html>')

#: What a browser sees when its code does not pair.
EXPIRED = (_HEAD + '<body><main><p>This code does not work.</p>'
           '<p>It may have expired.  Open the share window on the '
           'instrument and scan the new code.</p></main></body></html>')
