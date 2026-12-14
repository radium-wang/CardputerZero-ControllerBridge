'use strict';

// Local HTML to the official emulator's 320×170 LVGL canvas. stdin accepts
// one input per line. stdout contains only <uint32 LE length><RGB565 LE data>.
const { spawn } = require('node:child_process');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const readline = require('node:readline');
const { inflateSync } = require('node:zlib');
const { pathToFileURL } = require('node:url');

const {feedbackBridge} = require('./feedback.cjs');
const feedback = feedbackBridge(process.env.DS5_FEEDBACK, forwardMotion);
let mainFrame, feedbackContext;

const WIDTH = 320;
const HEIGHT = 170;
const chrome = process.env.DS5_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const prototype = process.argv[2] || path.resolve(__dirname, '../dualsense-receiver.html');
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const keys = {
  UP: ['ArrowUp', 38], DOWN: ['ArrowDown', 40], LEFT: ['ArrowLeft', 37], RIGHT: ['ArrowRight', 39],
  HOME: ['Home',36], M: ['m', 77], ENTER: ['Enter', 13], ESC: ['Escape', 27], TAB: ['Tab', 9], SPACE: [' ', 32],
};
const padIds = new Set('up down left right triangle circle cross square L1 L2 R1 R2 L3 R3 create options ps touch mute'.split(' '));

function paeth(a, b, c) {
  const p = a + b - c;
  const da = Math.abs(p - a), db = Math.abs(p - b), dc = Math.abs(p - c);
  return da <= db && da <= dc ? a : db <= dc ? b : c;
}

// Chromium screenshots are non-interlaced, 8-bit RGB/RGBA PNGs. Reverse
// their row filters before packing channels for LV_COLOR_FORMAT_RGB565.
function framebuffer(png) {
  if (!png.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))) throw Error('Invalid screenshot PNG');
  let channels;
  const chunks = [];
  for (let pos = 8; pos + 12 <= png.length;) {
    const length = png.readUInt32BE(pos), type = png.toString('ascii', pos + 4, pos + 8);
    const data = png.subarray(pos + 8, pos + 8 + length);
    if (type === 'IHDR') {
      if (data.readUInt32BE(0) !== WIDTH || data.readUInt32BE(4) !== HEIGHT ||
          data[8] !== 8 || ![2, 6].includes(data[9]) || data[12] !== 0) throw Error('Unexpected screenshot format');
      channels = data[9] === 2 ? 3 : 4;
    }
    if (type === 'IDAT') chunks.push(data);
    if (type === 'IEND') break;
    pos += length + 12;
  }
  if (!channels || !chunks.length) throw Error('Screenshot has no RGB data');
  const stride = WIDTH * channels, rowLength = stride + 1;
  const scan = inflateSync(Buffer.concat(chunks), {maxOutputLength: HEIGHT * rowLength});
  if (scan.length !== HEIGHT * rowLength) throw Error('Incomplete screenshot');
  const packet = Buffer.allocUnsafe(4 + WIDTH * HEIGHT * 2);
  packet.writeUInt32LE(packet.length - 4, 0);
  let out = 4;
  for (let y = 0; y < HEIGHT; y++) {
    const row = y * rowLength, filter = scan[row];
    if (filter > 4) throw Error('Invalid screenshot row filter');
    for (let x = 0; x < stride; x++) {
      const i = row + 1 + x;
      const a = x >= channels ? scan[i - channels] : 0;
      const b = y ? scan[i - rowLength] : 0;
      const c = y && x >= channels ? scan[i - channels - rowLength] : 0;
      if (filter === 1) scan[i] += a;
      if (filter === 2) scan[i] += b;
      if (filter === 3) scan[i] += (a + b) >> 1;
      if (filter === 4) scan[i] += paeth(a, b, c);
    }
    for (let i = row + 1; i < row + rowLength; i += channels) {
      packet.writeUInt16LE((scan[i] >> 3 << 11) | (scan[i + 1] >> 2 << 5) | (scan[i + 2] >> 3), out);
      out += 2;
    }
  }
  return packet;
}

let browser, profile, stopping = false, childExited;
let nextId = 0, partial = '', session;
const pending = new Map();

function request(method, params = {}, sessionId = session) {
  if (!browser || browser.exitCode !== null || browser.signalCode) return Promise.reject(Error('Chrome has exited'));
  const id = ++nextId;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { pending.delete(id); reject(Error('Chrome timed out on ' + method)); }, 10000);
    pending.set(id, {resolve, reject, timer});
    browser.stdio[3].write(JSON.stringify({method, params, id, sessionId}) + '\0');
  });
}

function receive(chunk) {
  partial += chunk;
  let end;
  while ((end = partial.indexOf('\0')) >= 0) {
    const message = JSON.parse(partial.slice(0, end));
    partial = partial.slice(end + 1);
    if (message.sessionId === session && message.method === 'Page.screencastFrame') {
      const {sessionId:frameId, data} = message.params;
      request('Page.screencastFrameAck', {sessionId:frameId}).catch(fail);
      if (drawerMoving && !stopping) sendFrame(framebuffer(Buffer.from(data, 'base64'))).catch(fail);
      continue;
    }
    if (message.sessionId === session && message.method === 'Runtime.executionContextCreated') {
      const c=message.params.context;
      if(c.auxData?.isDefault && c.auxData.frameId===mainFrame && c.origin.startsWith('file://')) feedbackContext=c.id;
    }
    if (message.sessionId === session && message.method === 'Runtime.executionContextDestroyed' && message.params.executionContextId===feedbackContext) {
      feedbackContext=undefined; pendingMotion=null; feedback.release();
    }
    if (message.sessionId === session && message.method === 'Runtime.bindingCalled' && message.params.name==='dsFeedbackCall') {
      const contextId=message.params.executionContextId;
      if(contextId!==feedbackContext) continue;
      try {
        const call=JSON.parse(message.params.payload);
        feedback.handle(call).then(result=>{
          if(!result || contextId!==feedbackContext || stopping) return;
          return request('Runtime.evaluate',{contextId,expression:`window.dsFeedbackReply(${call.id},${JSON.stringify(result)})`});
        }).catch(fail);
      } catch { /* Only the local app's validated messages enter the feedback service. */ }
      continue;
    }
    if (message.sessionId === session && message.method === 'Runtime.bindingCalled' &&
        message.params.name === 'dsFrameInvalidated') {
      if (message.params.payload.startsWith('drawer:')) sampleDrawer(Number(message.params.payload.slice(7)));
      else if (!drawerMoving) draw().catch(fail);
      continue;
    }
    const reply = pending.get(message.id);
    if (!reply) continue;
    clearTimeout(reply.timer);
    pending.delete(message.id);
    if (message.error) reply.reject(Error(message.error.message));
    else reply.resolve(message.result);
  }
}

let pendingMotion, sendingMotion=false;
async function forwardMotion(sample) {
  // Collapse samples while the web renderer is busy; one in-flight IPC at most.
  pendingMotion=sample;
  if(sendingMotion || !feedbackContext || stopping) return;
  sendingMotion=true;
  try {
    while(pendingMotion && feedbackContext && !stopping) {
      const newest=pendingMotion;pendingMotion=null;
      await request('Runtime.evaluate',{contextId:feedbackContext,
        expression:`window.dsNativeMotionEvent?.(${JSON.stringify(newest)})`});
    }
  } catch (error) { if(!stopping && feedbackContext) console.error('Motion:',error.message); }
  finally { sendingMotion=false; }
}

async function evaluate(expression) {
  const result = await request('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
  if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  return result.result.value;
}

async function gyroMeshScripts() {
  const directory = path.resolve(__dirname, '../gyro-mesh');
  const ids = ['ds5', 'edge', 'joycon', 'pro'];
  const [renderer, adapter, ...files] = await Promise.all([
    fs.readFile(path.join(directory, 'mesh-preview.js'), 'utf8'),
    fs.readFile(path.join(directory, 'device-view.js'), 'utf8'),
    ...ids.map(id => fs.readFile(path.join(directory, id + '.glb'))),
  ]);
  const encoded = Object.fromEntries(ids.map((id, i) => [id, files[i].toString('base64')]));
  // Browser-side function. Model bytes come from the checkout, with no file-origin
  // fetch permissions. Decode a GLB only on its first appearance in the viewport.
  function attach(files) {
    window.dsInstallGyroMeshView(id => {
      const text = atob(files[id]);
      const bytes = Uint8Array.from(text, character => character.charCodeAt(0));
      delete files[id];
      return bytes.buffer;
    });
  }
  const code = [renderer, adapter, `(${attach})(${JSON.stringify(encoded)});`].join('\n');
  return '<script>' + code.replace(/<\/script/gi, '<\\/script') + '</script>';
}

async function open() {
  const [fragment, gyro] = await Promise.all([fs.readFile(prototype, 'utf8'), gyroMeshScripts(), fs.access(chrome)]);
  profile = await fs.mkdtemp(path.join(os.tmpdir(), 'cardputerzero-ds5-render-'));
  browser = spawn(chrome, ['--headless', '--no-first-run', '--no-default-browser-check', '--disable-extensions',
    '--disable-background-networking', '--disable-component-update', '--hide-scrollbars', '--force-color-profile=srgb',
    '--disable-gpu', '--remote-debugging-pipe', '--user-data-dir=' + profile, 'about:blank'],
    {stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe']});
  childExited = new Promise(resolve => {
    browser.once('error', resolve);
    browser.once('exit', resolve);
  });
  browser.stdio[3].on('error', err => { if (!stopping) fail(err); });
  browser.stdio[4].setEncoding('utf8');
  browser.stdio[4].on('data', receive);
  browser.once('error', fail);
  browser.once('exit', () => { if (!stopping) fail(Error('Headless Chrome exited')); });
  const targets = await request('Target.getTargets');
  const tab = targets.targetInfos.find(target => target.type === 'page');
  if (!tab) throw Error('Chrome did not create a page');
  session = (await request('Target.attachToTarget', {targetId: tab.targetId, flatten: true})).sessionId;
  await request('Page.enable');
  mainFrame=(await request('Page.getFrameTree')).frameTree.frame.id;
  await request('Runtime.enable');
  await request('Runtime.addBinding',{name:'dsFeedbackCall'});
  await request('Runtime.addBinding', {name:'dsFrameInvalidated'});
  await request('Emulation.setDeviceMetricsOverride', {width: WIDTH, height: HEIGHT, deviceScaleFactor: 1, mobile: false});
  // Load on a trusted local-file origin so Gamepad API is available when
  // supported by Chrome. The content policy disables all network loads.
  const page = '<!doctype html><html lang="zh-CN"><meta charset="utf-8">' +
    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data:; font-src data:">' +
    '<style>html,body{margin:0;width:320px;height:170px;overflow:clip}' +
    '#ds5-receiver-design .ds-stage{padding:0!important}' +
    '#ds5-receiver-design :is(.ds-simulator,#ds-map-controls){display:none!important}</style>' +
    // Keep scripted captures independent of controllers already paired to this Mac.
    (process.env.DS5_CAPTURE_DIR ? '<script>Object.defineProperty(navigator,"getGamepads",{value:()=>[]})</script>' : '') +
    feedback.bootstrap + gyro + fragment + '</html>';
  const localPage = path.join(profile, 'device.html');
  await fs.writeFile(localPage, page);
  await request('Page.navigate', {url:pathToFileURL(localPage).href});
  for (let attempt = 0; attempt < 100; attempt++) {
    if (await evaluate("document.readyState === 'complete' && !!document.getElementById('ds-screen')")) break;
    await wait(20);
  }
  await evaluate("document.fonts.ready.then(()=>{const r=document.getElementById('ds-screen')?.getBoundingClientRect();if(r?.width!==320||r?.height!==170||r.x!==0||r.y!==0)throw Error('Invalid app viewport')})");
  const startModel=process.env.DS5_CAPTURE_DIR?null:process.env.DS5_START_MODEL;
  if(startModel){
    if(!['ds5','edge','joycon','pro'].includes(startModel)) throw Error('Unknown DS5_START_MODEL');
    const start = model => {
      const select=document.querySelector('#ds-profile');
      select.value=model;select.dispatchEvent(new Event('change',{bubbles:true}));
      const rendered=document.querySelector('.ds-pad-body')?.dataset.model;
      if(rendered!==model)throw Error('Requested model did not render: '+rendered);
      return document.querySelector('#ds-section')?.textContent+' · '+select.selectedOptions[0].textContent;
    };
    console.error('Opened',await evaluate(`(${start})(${JSON.stringify(startModel)})`));
  }
  const startPage=process.env.DS5_CAPTURE_DIR?'home':(process.env.DS5_START_PAGE||'home');
  if(startPage==='home'){
    const active=await evaluate("document.querySelector('#ds-rail [aria-current=page]')?.dataset.page");
    if(active!=='home')throw Error('Expected receiver home, got '+active);
    console.error('Opened page home');
  }
  if(startPage && startPage!=='home') {
    if(!['test','gyro'].includes(startPage)) throw Error('Unknown DS5_START_PAGE');
    const go = page => {
      document.querySelector('#ds-handle').click();
      document.querySelector('#ds-rail [data-page="test"]').click();
      if(page==='gyro')document.querySelector('#ds-map-gyro').click();
      if(document.querySelector(page==='gyro'?'#ds-gyro':'#ds-input-map').hidden)throw Error('Page did not open: '+page);
      document.activeElement?.blur();
      return page;
    };
    console.error('Opened page',await evaluate(`(${go})(${JSON.stringify(startPage)})`));
  }
  await evaluate(`new MutationObserver(()=>{if(!document.querySelector('#ds-feedback').hidden)window.dsFrameInvalidated('')})
    .observe(document.querySelector('#ds-feedback'),{subtree:true,childList:true,characterData:true,attributes:true})`);
  await evaluate("for(const event of ['ds-controller-device','ds-controller-input','ds-gyro-frame'])document.addEventListener(event,()=>window.dsFrameInvalidated(''))");
  await evaluate(`document.addEventListener('ds-drawer-motion', ({detail}) => {
    window.dsFrameInvalidated(matchMedia('(prefers-reduced-motion: reduce)').matches ? '' : 'drawer:' + detail.duration);
  });
  document.addEventListener('load', e => {
    if (e.target instanceof HTMLImageElement && e.target.closest('#ds-screen')) window.dsFrameInvalidated('');
  }, true)`);
}

let dirty = false, drawing, lastFrame, pendingFrame, writing;
let drawerMoving = false, drawerRevision = 0, drawerTimer, drawerPulse, pulsePending = false;
function wakeDrawerCompositor() {
  if (!drawerMoving || stopping || pulsePending) return;
  pulsePending = true;
  const started = performance.now();
  // Headless Chrome can stop reporting transform-only frames until a surface
  // capture requests a new composite. Only the screencast sends LCD pixels.
  request('Page.captureScreenshot', {format:'png', fromSurface:true,
    clip:{x:0, y:0, width:WIDTH, height:HEIGHT, scale:1}})
    .catch(fail).finally(() => {
      pulsePending = false;
      if (drawerMoving && !stopping) {
        drawerPulse = setTimeout(wakeDrawerCompositor, Math.max(0, 40 - (performance.now() - started)));
      }
    });
}
function sampleDrawer(duration) {
  // Chrome's compositor produces each intermediate CSS transform. Restarts
  // extend the same stream, including reversals from a partially open rail.
  if (!drawerMoving) {
    drawerMoving = true;
    request('Page.startScreencast', {format:'png', maxWidth:WIDTH, maxHeight:HEIGHT, everyNthFrame:1}).catch(fail);
    wakeDrawerCompositor();
  }
  ++drawerRevision;
  clearTimeout(drawerTimer);
  drawerTimer = setTimeout(() => {
    drawerMoving = false;
    clearTimeout(drawerPulse);
    request('Page.stopScreencast').catch(fail);
    draw().catch(fail);
  }, (Number.isFinite(duration) ? Math.max(0, Math.min(1000, duration)) : 220) + 40);
}

function sendFrame(packet) {
  // The LVGL host reads via a pipe. If it stalls, retain only the newest
  // complete LCD image instead of replaying stale animation frames later.
  pendingFrame = packet;
  if (!writing) writing = writeLatest().finally(() => {
    writing = undefined;
    if (pendingFrame && !stopping) sendFrame(pendingFrame).catch(fail);
  });
  return writing;
}

async function writeLatest() {
  while (pendingFrame && !stopping) {
    const packet = pendingFrame;
    pendingFrame = undefined;
    if (lastFrame && packet.equals(lastFrame)) continue;
    await new Promise((resolve, reject) => process.stdout.write(packet, err => err ? reject(err) : resolve()));
    lastFrame = packet;
  }
}

function draw() {
  dirty = true;
  if (!drawing) drawing = flushFrames().finally(() => { drawing = undefined; });
  return drawing;
}

async function flushFrames() {
  while (dirty && !stopping) {
    dirty = false;
    const revision = drawerRevision;
    const shot = await request('Page.captureScreenshot', {format: 'png', fromSurface: true,
      clip: {x: 0, y: 0, width: WIDTH, height: HEIGHT, scale: 1}});
    const packet = framebuffer(Buffer.from(shot.data, 'base64'));
    if (!stopping && !drawerMoving && revision === drawerRevision) await sendFrame(packet);
  }
}

async function confirmDemoFrame() {
  const readInputs = () => {
    const held = [...document.querySelectorAll('.ds-pad-key[aria-pressed="true"]')].map(key => key.dataset.padKey);
    const scopes = [...document.querySelectorAll('.ds-stick-scope')].map(scope => scope.getAttribute('aria-label'));
    const hud = document.querySelector('.ds-pad-readout')?.innerText.trim();
    return {held, scopes, hud};
  };
  const {held, scopes, hud} = await evaluate(`(${readInputs})()`);
  if (!held.includes('circle') || !held.includes('up') || !scopes[0]?.includes('X -71%，Y -71%') ||
      !scopes[1]?.includes('X 71%，Y 71%') || !hud?.includes('○')) {
    throw Error('Expected two buttons and independent stick positions. ' + JSON.stringify({held, scopes, hud}));
  }
  await draw();
  const description = [...held, ...scopes, hud].join(' · ');
  console.error('DS5 self-test frame:', description);
  await fs.writeFile(path.join(process.env.DS5_CAPTURE_DIR, '.input-ready'), description);
}

const rollKeys = {L1:'q', triangle:'e'};
const heldRoll = new Set();
// Capture-only rendezvous. The native SDL reader waits for this exact RGB565
// buffer to arrive and be presented before reading its own window.
async function confirmGalleryFrame(name) {
  await evaluate("document.fonts.ready.then(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))");
  while (drawerMoving && !stopping) await wait(20);
  const state = await evaluate(`({
    tab:document.querySelector('#ds-rail [aria-current=page]').dataset.page,
    open:document.querySelector('#ds-handle').getAttribute('aria-expanded')==='true',
    model:document.querySelector('.ds-pad-body').dataset.model,
    gyro:!document.querySelector('#ds-gyro').hidden,
    feedback:!document.querySelector('#ds-feedback').hidden,
    mesh:!!window.dsGyroMeshView
  })`);
  if (name.startsWith('keys-')) {
    const [,page,drawer] = name.split('-');
    const actual = state.gyro ? 'gyro' : state.feedback ? 'feedback' : state.tab;
    const contained = await evaluate(`(() => {
      const lcd = document.querySelector('#ds-screen'), rect = lcd.getBoundingClientRect();
      const focused = document.activeElement;
      return rect.x === 0 && rect.y === 0 && scrollX === 0 && scrollY === 0 &&
        (focused === document.body || focused === document.documentElement || lcd.contains(focused));
    })()`);
    if (actual !== page || state.open !== (drawer === 'open') || !contained) {
      throw Error(name + ': shell input left the expected page or LCD focus ' + JSON.stringify(state));
    }
    console.error('Native input OK:', name);
  } else {
    const menu = name.startsWith('menu-');
    const [model, angle] = menu ? [] : name.split('-');
    const tab = ({home:'home',management:'pad',drawer:'pad',diagnostics:'diag','menu-open':'home','menu-pad':'pad','menu-test':'test','menu-close':'test'})[name] || 'test';
    if (state.tab !== tab || state.open !== (name === 'drawer' || (menu && name !== 'menu-close')) ||
        state.feedback !== (name === 'feedback') ||
        state.gyro !== Boolean(angle && angle !== '2d') ||
        (angle && state.model !== model) || (state.gyro && !state.mesh)) {
      throw Error(name + ': unexpected gallery state ' + JSON.stringify(state));
    }
  }
  await draw();
  let hash = 2166136261;
  for (const value of lastFrame.subarray(4)) hash = Math.imul(hash ^ value, 16777619);
  const marker = path.join(process.env.DS5_GALLERY_DIR, '.' + name + '.ready');
  await fs.writeFile(marker + '.tmp', String(hash >>> 0));
  await fs.rename(marker + '.tmp', marker);
}

async function input(line) {
  if (stopping) return;
  if (line === 'QUIT') { await close(); return; }
  if (process.env.DS5_GALLERY_DIR && /^GALLERY [a-z0-9-]+$/.test(line)) {
    await confirmGalleryFrame(line.slice(8));
    return;
  }
  if (Object.hasOwn(keys, line)) {
    const probe = process.env.DS5_CAPTURE_DIR && !process.env.DS5_GALLERY_DIR && ['HOME','ESC','DOWN','UP'].includes(line);
    const drawerState = () => evaluate("({open:document.querySelector('#ds-handle').getAttribute('aria-expanded')==='true',page:document.querySelector('#ds-rail [aria-current=page]').dataset.page})");
    const before = probe ? await drawerState() : null;
    const [key, keyCode] = keys[line], code = line === 'SPACE' ? 'Space' : line === 'M' ? 'KeyM' : key;
    for (const type of ['keyDown', 'keyUp']) {
      const text = type==='keyDown' && line==='ENTER' ? '\r' : type==='keyDown' && line==='SPACE' ? ' ' : undefined;
      await request('Input.dispatchKeyEvent', {type, key, code, text, unmodifiedText:text, windowsVirtualKeyCode: keyCode, nativeVirtualKeyCode: keyCode});
    }
    if (before) {
      const after=await drawerState();
      if(line==='HOME' || (line==='ESC' && before.page!=='test')) {
        if(after.open===before.open || after.page!==before.page) throw Error('Home did not toggle the current tab drawer');
        console.error('Home',after.open?'opened':'closed',after.page);
      } else if(['UP','DOWN'].includes(line) && !before.open) {
        if(after.open || after.page!==before.page) throw Error('Closed drawer moved on an arrow key');
        await fs.writeFile(path.join(process.env.DS5_CAPTURE_DIR,'.closed-nav-ready'),after.page);
      }
    }
  } else {
    const click = /^X(\d+),(\d+)$/.exec(line);
    const press = /^PAD (\w+) ([01])$/.exec(line);
    const axis = /^AXIS (LX|LY|RX|RY|L2|R2) (-?\d{1,3})$/.exec(line);
    const stick = /^STICK ([LR]) (-?\d{1,3}) (-?\d{1,3})$/.exec(line);
    if (click && Number(click[1]) < WIDTH && Number(click[2]) < HEIGHT) {
      for (const type of ['mousePressed', 'mouseReleased']) {
        await request('Input.dispatchMouseEvent', {type, x: Number(click[1]), y: Number(click[2]), button: 'left', clickCount: 1});
      }
    } else if (press && padIds.has(press[1])) {
      const id=press[1],down=press[2]==='1',roll=rollKeys[id];
      const gyroKey=roll && (heldRoll.has(id) || (down && await evaluate("document.querySelector('#ds-gyro')?.hidden===false")));
      if(gyroKey) {
        if(down) heldRoll.add(id); else heldRoll.delete(id);
        const code=roll.toUpperCase().charCodeAt(0);
        await request('Input.dispatchKeyEvent',{type:down?'keyDown':'keyUp', key:roll, code:'Key'+roll.toUpperCase(), windowsVirtualKeyCode:code,nativeVirtualKeyCode:code});
      } else {
        const detail=JSON.stringify({id,down});
        await evaluate("document.dispatchEvent(new CustomEvent('ds-preview-pad',{detail:" + detail + '}))');
      }
    } else if (stick || axis) {
      const values = stick ? [[stick[1] + 'X', Number(stick[2])], [stick[1] + 'Y', Number(stick[3])]]
                           : [[axis[1], Number(axis[2])]];
      // Apply a whole stick in one browser task before capturing its new position.
      const applyAxes = entries => {
        for (const [id, value] of entries) {
          const range = document.querySelector(`[data-pad-axis="${id}"]`);
          if (!range || Number(range.value) === value) continue;
          range.value = value;
          range.dispatchEvent(new Event('input', {bubbles: true}));
        }
      };
      await evaluate(`(${applyAxes})(${JSON.stringify(values)})`);
    } else return;
  }
  if (line === 'PAD circle 1' && process.env.DS5_CAPTURE_DIR) await confirmDemoFrame();
  if (!drawerMoving) draw().catch(fail);
}

async function close(failed = false) {
  if (stopping) return;
  stopping = true;
  feedback.close();
  clearTimeout(drawerTimer);
  clearTimeout(drawerPulse);
  if (browser) {
    if (browser.exitCode === null && !browser.signalCode) browser.kill('SIGTERM');
    await Promise.race([childExited, wait(700)]);
    if (browser.exitCode === null && !browser.signalCode) {
      browser.kill('SIGKILL');
      await Promise.race([childExited, wait(700)]);
    }
  }
  for (const p of pending.values()) { clearTimeout(p.timer); p.reject(Error('Renderer closed')); }
  pending.clear();
  if (profile) await fs.rm(profile, {recursive: true, force: true, maxRetries: 3, retryDelay: 80});
  process.exit(failed ? 1 : 0);
}

function fail(err) {
  if (stopping) return;
  console.error('DS5 renderer:', err.message);
  close(true).catch(() => process.exit(1));
}
for (const signal of ['SIGTERM', 'SIGINT', 'SIGHUP']) process.on(signal, () => close().catch(fail));
process.stdout.on('error', err => err.code === 'EPIPE' ? close().catch(fail) : fail(err));
const ready = open().then(draw);
ready.catch(fail);
let queue = ready;
const lines = readline.createInterface({input: process.stdin});
lines.on('line', line => {
  if (line.trim() === 'QUIT') { queue.finally(() => close()).catch(fail); return; }
  queue = queue.then(() => input(line.trim())).catch(fail);
});
lines.once('close', () => queue.finally(() => close()).catch(fail));
