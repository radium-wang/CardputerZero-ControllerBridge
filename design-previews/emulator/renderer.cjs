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
const feedback = feedbackBridge(process.env.DS5_FEEDBACK);
let mainFrame, feedbackContext;

const WIDTH = 320;
const HEIGHT = 170;
const chrome = process.env.DS5_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const prototype = process.argv[2] || path.resolve(__dirname, '../dualsense-receiver.html');
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const keys = {
  UP: ['ArrowUp', 38], DOWN: ['ArrowDown', 40], LEFT: ['ArrowLeft', 37], RIGHT: ['ArrowRight', 39],
  ENTER: ['Enter', 13], ESC: ['Escape', 27], TAB: ['Tab', 9], SPACE: [' ', 32],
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
    if (message.sessionId === session && message.method === 'Runtime.executionContextCreated') {
      const c=message.params.context;
      if(c.auxData?.isDefault && c.auxData.frameId===mainFrame && c.origin.startsWith('file://')) feedbackContext=c.id;
    }
    if (message.sessionId === session && message.method === 'Runtime.executionContextDestroyed' && message.params.executionContextId===feedbackContext) feedbackContext=undefined;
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
      draw().catch(fail);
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

async function evaluate(expression) {
  const result = await request('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
  if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  return result.result.value;
}

async function open() {
  const [fragment] = await Promise.all([fs.readFile(prototype, 'utf8'), fs.access(chrome)]);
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
    '<style>html,body{margin:0;overflow:hidden}#ds5-receiver-design .ds-stage{padding:0!important}</style>' +
    feedback.bootstrap + fragment + '</html>';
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
  await evaluate(`new MutationObserver(()=>{if(!document.querySelector('#ds-feedback').hidden)window.dsFrameInvalidated('')})
    .observe(document.querySelector('#ds-feedback'),{subtree:true,childList:true,characterData:true,attributes:true})`);
  await evaluate("for(const event of ['ds-controller-device','ds-controller-input'])document.addEventListener(event,()=>window.dsFrameInvalidated(''))");
}

let dirty = false, drawing, settleTimer, lastFrame;
function draw() {
  dirty = true;
  if (!drawing) drawing = flushFrames().finally(() => { drawing = undefined; });
  return drawing;
}

async function flushFrames() {
  while (dirty && !stopping) {
    dirty = false;
    const shot = await request('Page.captureScreenshot', {format: 'png', fromSurface: true,
      clip: {x: 0, y: 0, width: WIDTH, height: HEIGHT, scale: 1}});
    const packet = framebuffer(Buffer.from(shot.data, 'base64'));
    if (!stopping && (!lastFrame || !packet.equals(lastFrame))) {
      await new Promise((resolve, reject) => process.stdout.write(packet, err => err ? reject(err) : resolve()));
      lastFrame = packet;
    }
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

async function input(line) {
  if (stopping) return;
  if (line === 'QUIT') { await close(); return; }
  if (Object.hasOwn(keys, line)) {
    const [key, keyCode] = keys[line], code = line === 'SPACE' ? 'Space' : key;
    for (const type of ['keyDown', 'keyUp']) {
      const text = type==='keyDown' && line==='ENTER' ? '\r' : type==='keyDown' && line==='SPACE' ? ' ' : undefined;
      await request('Input.dispatchKeyEvent', {type, key, code, text, unmodifiedText:text, windowsVirtualKeyCode: keyCode, nativeVirtualKeyCode: keyCode});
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
      const detail = JSON.stringify({id: press[1], down: press[2] === '1'});
      await evaluate("document.dispatchEvent(new CustomEvent('ds-preview-pad',{detail:" + detail + '}))');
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
  // Commit promptly, then sample the final frame after drawer animation.
  draw().catch(fail);
  clearTimeout(settleTimer);
  settleTimer = setTimeout(() => draw().catch(fail), 160);
}

async function close(failed = false) {
  if (stopping) return;
  stopping = true;
  feedback.close();
  clearTimeout(settleTimer);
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
