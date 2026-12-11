'use strict';
const {spawn} = require('node:child_process');
const {randomUUID} = require('node:crypto');
const readline = require('node:readline');
const token = randomUUID();
const unavailable = message => ({ok:false, effects:[], message});

// This function runs in the trusted local main frame before the receiver app starts.
function installFeedback(token, capture) {
  // Reproducible capture uses only the simulator key sequence, also with peripherals attached.
  if (capture) Object.defineProperty(navigator, 'getGamepads', {value: () => []});
  window.dsReceiverEmulator = true;
  let current, intent, serial = 0;
  const replies = new Map();
  const reject = message => ({ok:false, effects:[], message});
  function call(request) {
    const id = ++serial;
    return new Promise(resolve => {
      const timeout = setTimeout(() => {replies.delete(id);resolve(reject('macOS 反馈服务未响应'));}, 4000);
      replies.set(id, answer => {clearTimeout(timeout); resolve(answer);});
      window.dsFeedbackCall(JSON.stringify({token,id,...request}));
    });
  }
  window.dsFeedbackReply = (id, answer) => { const finish=replies.get(id); replies.delete(id); finish?.(answer); };
  function arm(event) {
    if (!event.isTrusted || (event.type==='keydown' && (event.key!=='Enter' || event.repeat))) return;
    const button=event.target.closest?.('#ds-feedback button[data-feedback-effect]');
    if (button && !button.disabled && button.getClientRects().length)
      intent={effect:button.dataset.feedbackEffect, until:performance.now()+1500};
  }
  document.addEventListener('click',arm,true);
  document.addEventListener('keydown',arm,true);
  document.addEventListener('ds-controller-device',({detail})=>{
    if (detail.connected) current=detail;
    else if (current?.id===detail.id) {current=null;intent=null;void call({action:'stop'});}
  });
  window.dsNativeFeedback = async ({action,model,side=null,effect}) => {
    if (action==='stop') {intent=null;return call({action});}
    if (!current || current.model!==model || (current.side??null)!==side || document.hidden)
      return reject('请先连接相应的实体手柄');
    // Confirm the live selected device still exists in the browser API at the time of use.
    const pads=Array.from(navigator.getGamepads?.()??[]).filter(p=>p?.connected && current.id.split(' + ').includes(p.id));
    const selected=window.dsControllerHardware?.select(pads);
    if (!selected || selected.model!==model || (selected.side??null)!==side || selected.id!==current.id)
      return reject('实体手柄已断开或发生切换');
    if (action==='play') {
      const valid=intent?.effect===effect && performance.now()<=intent.until;
      intent=null;
      if (!valid) return reject('请按反馈测试页上的对应按钮');
    } else if (action!=='capabilities') return reject('不支持的操作');
    return call({action,model,side,effect});
  };
}

function feedbackBridge(helper) {
  const pending = new Map();
  let child, counter=0, ended=false;
  function lost(){
    ended=true;
    for(const finish of pending.values()) finish(unavailable('macOS 反馈服务已退出'));
    pending.clear();
  }
  if(helper && !process.env.DS5_CAPTURE_DIR){
    child=spawn(helper,[],{stdio:['pipe','pipe','inherit']});
    child.on('error',lost);child.on('exit',lost);child.stdin.on('error',lost);
    readline.createInterface({input:child.stdout}).on('line',line=>{
      try {
        const {id,...answer}=JSON.parse(line);
        const finish=pending.get(id);pending.delete(id);finish?.(answer);
      } catch { /* Ignore malformed output; the pending call has a bounded timeout. */ }
    });
  }
  async function handle(call) {
    if(call.token!==token || !Number.isSafeInteger(call.id) || !['stop','play','capabilities'].includes(call.action)) return;
    if (!child || ended) return unavailable('macOS 反馈服务不可用');
    const id=++counter;
    return new Promise(resolve=>{
      const timeout=setTimeout(()=>{pending.delete(id);resolve(unavailable('macOS 反馈请求超时'));},3000);
      pending.set(id,answer=>{clearTimeout(timeout);resolve(answer);});
      child.stdin.write(JSON.stringify({id,action:call.action,model:call.model,side:call.side,effect:call.effect})+'\n');
    });
  }
  return {
    bootstrap:`<script>(${installFeedback})(${JSON.stringify(token)},${Boolean(process.env.DS5_CAPTURE_DIR)})</script>`, handle,
    close(){if(child && !ended)child.stdin.end();},
  };
}
module.exports = {feedbackBridge};
