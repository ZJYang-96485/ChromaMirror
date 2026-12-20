import {delay} from './chrome.mjs';

// All hooks are injected only in our throwaway test tab. No instrumentation ships in the lab.
export function probe(){
  const get=id=>document.querySelector('[data-op="'+id+'"]');
  const data={click:[],key:[],slider:[],handler:[],frame:[],draw:[],long:[],dispatch:[],hidden:0,changes:0,svg:0,clickJS:[],keyJS:[],sliderJS:[],coalesced:0};
  let last=0,active=0,seq=0,dirty=0;
  const figure=document.getElementById('figure');
  const observe=new MutationObserver(records=>{
    data.changes++;
    if(records.some(r=>r.target===figure))data.svg++;
    if(dirty){data.draw.push(performance.now()-dirty);dirty=0}
  });
  observe.observe(figure,{subtree:true,characterData:true,childList:true,attributes:true});
  new PerformanceObserver(list=>data.long.push(...list.getEntries().map(x=>x.duration))).observe({type:'longtask'});
  document.addEventListener('visibilitychange',()=>{if(document.hidden)data.hidden++});
  const frame=t=>{
    if(last && t<active)data.frame.push(t-last);
    last=t;requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
  for(const name of ['click','keydown','input']){
    document.addEventListener(name,e=>{
      if(!e.isTrusted || (name==='click'&&!e.target.closest('button')))return;
      const start=performance.now(),kind=name==='input'?'slider':name==='keydown'?'key':'click';
      active=start+120;
      const current=++seq;
      data.dispatch.push(start-e.timeStamp);
      dirty=start;
      requestAnimationFrame(()=>{
        if(current!==seq){data.coalesced++;return}
        requestAnimationFrame(()=>data[kind].push(performance.now()-e.timeStamp));
      });
      e._start=start;e._kind=kind;
    },true);
    window.addEventListener(name,e=>{if(e._start){const ms=performance.now()-e._start;data.handler.push(ms);data[e._kind+'JS'].push(ms)}});
  }
  window.bench={data,get,locate(id){
    const el=get(id);
    if(!el)throw Error('Unavailable '+id+' '+[...document.querySelectorAll('[data-op]')].map(e=>e.dataset.op));
    const r=el.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
    if(document.elementFromPoint(x,y)!==el || document.hidden)throw Error('Not exposed: '+id+' '+document.visibilityState+' '+document.elementFromPoint(x,y)?.outerHTML.slice(0,80));
    return {x,y,w:r.width,changes:data.changes};
  }};
}

export function driver(b){
  const {evaluate:js,send}=b;
  async function locate(id){
    // Do not count background-tab time as interaction time.
    if(await js('document.hidden')){
      await send('Page.bringToFront');
      for(let i=0;i<200 && await js('document.hidden');i++)await delay(100);
    }
    return js('bench.locate('+JSON.stringify(id)+')');
  }
  const mouse=(type,x,y,count=1,down=true)=>send('Input.dispatchMouseEvent',{
    type,x,y,button:down?'left':'none',buttons:down && type!=='mouseReleased'?1:0,clickCount:type==='mouseMoved'?0:count
  });
  const clickAt=async({x,y},count=1)=>{
    await mouse('mousePressed',x,y,count);
    await mouse('mouseReleased',x,y,count);
  };
  const key=async(key,repeat=0)=>{
    const virtual={Enter:13,Escape:27,Tab:9,' ':32,ArrowLeft:37,ArrowRight:39,Home:36,End:35}[key]||key.charCodeAt(0);
    const code=key===' '?'Space':/^\d$/.test(key)?'Digit'+key:key;
    const fire=(type,autoRepeat=false)=>send('Input.dispatchKeyEvent',{type,code,key,windowsVirtualKeyCode:virtual,nativeVirtualKeyCode:virtual,autoRepeat});
    await fire('rawKeyDown');
    for(let i=0;i<repeat;i++)await fire('rawKeyDown',true);
    await fire('keyUp');
  };
  const drag=async(id,steps=24)=>{
    const {x,y,w}=await locate(id);
    await mouse('mousePressed',x-w*.46,y);
    for(let i=1;i<=steps;i++){
      const value= i<=steps*.7 ? i/(steps*.7) : 1-(i-steps*.7)/steps;
      await mouse('mouseMoved',x+w*(value-.5)*.92,y);
    }
    await mouse('mouseReleased',x+.184*w,y);
    await delay(45);
  };
  return {locate,clickAt,mouse,key,drag,click:async id=>clickAt(await locate(id))};
}
