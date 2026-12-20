// Button actions commit in the input event. Only continuous updates share a paint.
(() => {
  'use strict';
  const lab=Lab.create(), idleMs=120000;
  let timer,deadline,last,frame;
  function paint(id){
    if(frame)cancelAnimationFrame(frame);
    frame=null;
    View.render(lab,id);
  }
  function reset(){
    clearTimeout(timer);
    deadline=last=null;
    Lab.activate(lab,'reset');
    View.clear();
    paint('reset');
  }
  function execute(id,value){
    if(id==='reset'){reset();return}
    if(!Lab.activate(lab,id,value))return;
    clearTimeout(timer);
    deadline=performance.now()+idleMs;
    timer=setTimeout(reset,idleMs);
    if(value!==undefined){
      if(!frame)frame=requestAnimationFrame(()=>paint(id));
    }else{
      if(['again','apply'].includes(id))View.clear();
      paint(id);
    }
  }
  function control(target){
    const node=target.closest('[data-op]');
    return node&&!node.closest('[hidden]')?node:null;
  }
  document.addEventListener('input',e=>{
    const node=control(e.target);
    if(node?.type==='range')execute(node.dataset.op,Number(node.value));
  });
  document.addEventListener('click',e=>{
    const node=control(e.target);
    if(!node||node.tagName!=='BUTTON')return;
    const id=node.dataset.op;
    if(e.detail>0){
      // Protect a second press on a newly exposed action, never lock all controls.
      if(last && e.detail>=2 && id!=='reset' && (id!==last.id||last.label!==node.textContent)
          && Math.hypot(e.clientX-last.x,e.clientY-last.y)<=7)return;
      last={id,x:e.clientX,y:e.clientY,label:node.textContent};
      node.blur();
    }else last=null;
    execute(id);
  });
  document.addEventListener('keydown',e=>{
    if(e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey)return;
    if(e.repeat&&['Enter',' ','1','2','3','4','Escape'].includes(e.key)){
      e.preventDefault();return;
    }
    if((e.key==='Enter'||e.key===' ')&&e.target.tagName==='BUTTON')return;
    if(e.target.type==='range'&&e.key!=='Escape')return;
    const id=Lab.shortcut(lab,e.key);
    if(id){e.preventDefault();last=null;execute(id)}
  });
  document.addEventListener('visibilitychange',()=>{
    if(!document.hidden&&deadline&&performance.now()>=deadline)reset();
  });
  window.addEventListener('pagehide',reset);
  View.mount();
  paint();
})();
