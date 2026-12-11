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
  let current, intent, serial = 0, motion, motionSerial=0;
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
    else if (current?.id===detail.id) {current=null;intent=null;void stopMotion();void call({action:'stop'});}
  });
  function checkDevice(model,side) {
    if (!current || current.model!==model || (current.side??null)!==side || document.hidden)
      return reject('请先连接相应的实体手柄');
    // Confirm the live selected device still exists in the browser API at the time of use.
    const pads=Array.from(navigator.getGamepads?.()??[]).filter(p=>p?.connected && current.id.split(' + ').includes(p.id));
    const selected=window.dsControllerHardware?.select(pads);
    if (!selected || selected.model!==model || (selected.side??null)!==side || selected.id!==current.id)
      return reject('实体手柄已断开或发生切换');
    return null;
  }
  function stopMotion() {
    if (!motion) return Promise.resolve({ok:true});
    motion=null;
    return call({action:'motionStop'});
  }
  document.addEventListener('visibilitychange',()=>{if(document.hidden)void stopMotion();});
  window.addEventListener('pagehide',()=>void stopMotion());
  document.addEventListener('DOMContentLoaded',()=>{
    const panel=document.getElementById('ds-gyro');
    if(panel)new MutationObserver(()=>{if(panel.hidden)void stopMotion();}).observe(panel,{attributes:true,attributeFilter:['hidden']});
  },{once:true});
  window.dsNativeMotion = async ({action,model,side=null}) => {
    if(action==='stop') return stopMotion();
    if(action!=='start') return reject('不支持的操作');
    const panel=document.getElementById('ds-gyro');
    if(!panel || panel.hidden) return reject('请先打开陀螺仪页');
    const invalid=checkDevice(model,side);
    if(invalid) return invalid;
    const stream=++motionSerial;
    motion={model,side,stream};
    const result=await call({action:'motionStart',model,side,stream});
    if(motion?.stream!==stream) return reject('姿态会话已结束');
    if(!result.ok) {motion=null;void call({action:'motionStop'});}
    return result;
  };
  window.dsNativeMotionEvent = ({event,stream,model,side,x,y,z,w,message}) => {
    if(!motion || (stream!=null && motion.stream!==stream)) return;
    if(event==='motionEnd') {
      const identity=motion; motion=null;
      document.dispatchEvent(new CustomEvent('ds-controller-motion-status',{detail:{...identity,message}}));
    } else if(event==='pose' && model===motion.model && side===motion.side &&
        [x,y,z,w].every(Number.isFinite) && !document.hidden && !document.getElementById('ds-gyro')?.hidden) {
      document.dispatchEvent(new CustomEvent('ds-controller-pose',{detail:{model,side,x,y,z,w}}));
    }
  };
  window.dsNativeFeedback = async ({action,model,side=null,effect}) => {
    if (action==='stop') {intent=null;return call({action});}
    const invalid=checkDevice(model,side);
    if(invalid) return invalid;
    if (action==='play') {
      const valid=intent?.effect===effect && performance.now()<=intent.until;
      intent=null;
      if (!valid) return reject('请按反馈测试页上的对应按钮');
    } else if (action!=='capabilities') return reject('不支持的操作');
    return call({action,model,side,effect});
  };
}

function feedbackBridge(helper,onMotion=()=>{}) {
  const pending = new Map();
  let child, counter=0, ended=false;
  function lost(){
    if(ended)return;
    ended=true;
    onMotion({event:'motionEnd',message:'macOS 姿态服务已退出'});
    for(const finish of pending.values()) finish(unavailable('macOS 反馈服务已退出'));
    pending.clear();
  }
  if(helper && !process.env.DS5_CAPTURE_DIR){
    child=spawn(helper,[],{stdio:['pipe','pipe','inherit']});
    child.on('error',lost);child.on('exit',lost);child.stdin.on('error',lost);
    readline.createInterface({input:child.stdout}).on('line',line=>{
      try {
        const {id,...answer}=JSON.parse(line);
        if(answer.event==='pose' || answer.event==='motionEnd') {onMotion(answer);return;}
        const finish=pending.get(id);pending.delete(id);finish?.(answer);
      } catch { /* Ignore malformed output; the pending call has a bounded timeout. */ }
    });
  }
  async function handle(call) {
    if(call.token!==token || !Number.isSafeInteger(call.id) || !['stop','play','capabilities','motionStart','motionStop'].includes(call.action)) return;
    if (!child || ended) return unavailable('macOS 反馈服务不可用');
    const id=++counter;
    return new Promise(resolve=>{
      const timeout=setTimeout(()=>{pending.delete(id);resolve(unavailable('macOS 反馈请求超时'));},3000);
      pending.set(id,answer=>{clearTimeout(timeout);resolve(answer);});
      child.stdin.write(JSON.stringify({id,action:call.action,model:call.model,side:call.side,effect:call.effect,stream:call.stream})+'\n');
    });
  }
  return {
    bootstrap:`<script>(${installFeedback})(${JSON.stringify(token)},${Boolean(process.env.DS5_CAPTURE_DIR)})</script>`, handle,
    release(){
      if(child && !ended) for(const action of ['motionStop','stop']) child.stdin.write(JSON.stringify({id:++counter,action})+'\n');
    },
    close(){if(child && !ended)child.stdin.end();},
  };
}
module.exports = {feedbackBridge};
