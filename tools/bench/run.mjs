// node tools/bench/run.mjs [--baseline PATH_TO_KIT] [--seconds N] [--visits N] [--name run]
import {spawn,execFileSync} from 'node:child_process';
import {writeFileSync,mkdirSync} from 'node:fs';
import {parseArgs} from 'node:util';
import {join} from 'node:path';
import {once} from 'node:events';
import {browser,delay} from './chrome.mjs';
import {driver,probe} from './input.mjs';

const {values:o}=parseArgs({options:{baseline:{type:'string'},seconds:{type:'string',default:'600'},visits:{type:'string',default:'100'},name:{type:'string',default:'benchmark'}}});
if(!/^[a-zA-Z0-9_-]+$/.test(o.name))throw Error('Invalid run name');
const dir='runs/cp041';mkdirSync(dir,{recursive:true});
const sec=Number(o.seconds),minimum=Number(o.visits);
if(!Number.isInteger(minimum)||minimum<1||!Number.isFinite(sec)||sec<0)throw Error('Use a positive visit count and nonnegative duration');
const stats=arr=>{
  if(!arr.length)return {n:0};
  const a=arr.slice().sort((x,y)=>x-y),q=p=>Number(a[Math.ceil(p*a.length)-1].toFixed(4));
  return {n:a.length,median:q(.5),p95:q(.95),p99:q(.99),max:q(1)};
};
const info=(...args)=>execFileSync(args[0],args.slice(1),{encoding:'utf8'}).trim();
const launch=async()=>{
  const t=performance.now();
  const p=o.baseline?spawn('.venv/bin/python',['-B','-S',join(o.baseline,'webui/app.py'),'--no-open']):spawn('./cp041',['--no-open']);
  const address=await new Promise((resolve,reject)=>{
    p.once('exit',()=>reject(Error('Loopback server exited')));
    p.stderr.on('data',m=>process.stderr.write(m));
    p.stdout.on('data',m=>{const match=m.toString().match(/http:\/\/127\.0\.0\.1:\d+\//);if(match)resolve(match[0]);else reject(Error('No loopback URL '+m))});
  });
  return {p,t,address};
};
const chromeStart=performance.now();
const b=await browser();
const chromeSetupMs=performance.now()-chromeStart;
const {send,evaluate:js}=b;
const d=driver(b);
let server;
const res={protocol:2,baseline:!!o.baseline,chrome:b.version,os:info('sw_vers','-productVersion'),
  hardware:info('sysctl','-n','hw.model','hw.memsize','hw.ncpu','machdep.cpu.brand_string').split('\n'),
  visits:0,clicks:0,keys:0,sweeps:0,rapid:0,lights:0,resets:0,lost:0,skipped:0,viewports:{}};
const save=()=>writeFileSync(join(dir,o.name+'.json'),JSON.stringify(res,null,2)+'\n');
const closeServer=async()=>{if(server?.p.exitCode===null && !server.p.signalCode){const exit=once(server.p,'exit'); server.p.kill('SIGINT');await exit}};
try{
  const startup=[],loads=[];
  for(let i=0;i<5;i++){
    if(server)await closeServer();
    server=await launch();
    await b.navigate(server.address);
    await js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))');
    startup.push(performance.now()-server.t);
    if(i===0)res.firstOpenWithChromeMs=Number((chromeSetupMs+startup[0]).toFixed(2));
    loads.push(await js('performance.getEntriesByType("navigation")[0].domContentLoadedEventEnd'));
  }
  res.startup=stats(startup);res.domReady=stats(loads);
  res.screen=await js('[screen.width,screen.height,devicePixelRatio,innerWidth,innerHeight,document.visibilityState]');
  const refresh=await js('new Promise(resolve=>{let a=[];function r(t){a.push(t);if(a.length<100)requestAnimationFrame(r);else resolve(a.slice(1).map((x,i)=>x-a[i]))}requestAnimationFrame(r)})');
  res.cadence=stats(refresh);
  console.log('Visible Chrome ready',res.screen,res.cadence,res.startup);
  res.inference=stats(await js('(()=>{let sum=0,r=[];for(let i=0;i<550;i++){let t=performance.now();for(let j=0;j<100;j++)sum+=Toy.predict([i%255,j,91]).score;if(i>=50)r.push((performance.now()-t)/100)}return sum?r:[]})()'));
  await js('('+probe.toString()+')()');
  let prev;
  const cpu=[],rss=[],heap=[],nodes=[],layout=[],script=[],longRun=[];
  async function sample(){
    const now=performance.now(),{processInfo:ps}=await send('SystemInfo.getProcessInfo',{},null);
    const {metrics}=await send('Performance.getMetrics');
    const m=Object.fromEntries(metrics.map(x=>[x.name,x.value]));
    const cur={time:now,procs:new Map(ps.map(p=>[p.id,p.cpuTime])),m};
    if(prev){
      const seconds=(now-prev.time)/1000;
      const used=ps.reduce((acc,p)=>acc+(p.cpuTime-(prev.procs.get(p.id)??p.cpuTime)),0);
      cpu.push(100*used/seconds);
      layout.push(1000*(m.LayoutDuration+m.RecalcStyleDuration-prev.m.LayoutDuration-prev.m.RecalcStyleDuration)/seconds);
      script.push(1000*(m.ScriptDuration-prev.m.ScriptDuration)/seconds);
    }
    prev=cur;
    const resident=info('ps','-o','rss=','-p',ps.map(p=>p.id).join(',')).split(/\s+/).reduce((s,x)=>s+Number(x),0)/1024;
    rss.push(resident);heap.push(m.JSHeapUsedSize/1048576);nodes.push(m.Nodes);
    longRun.push([res.visits,now,heap.at(-1),resident]);
  }
  const sizes=[res.screen.slice(3,5),[1280,800],[1366,768],[1440,900],[1920,1080],res.screen.slice(0,2)];
  const duration=sec*1000,start=performance.now();
  await sample();
  const check=async expr=>{if(!await js(expr)){res.skipped++;throw Error('Unexpected state '+expr)}};
  let index=-1;
  const pace=48; // Same spacing across variants. Fast triples omit the spacing.
  async function action(id,key,rapid=false){
    const pos=await d.locate(id);
    if(key){await d.key(key);res.keys++}else{await d.clickAt(pos);res.clicks++}
    if(!await js('bench.data.changes>'+pos.changes)){res.lost++;throw Error('Input lost: '+id)}
    if(!rapid)await delay(pace);
  }
  async function snapshot(label){
    const data=await js('bench.data');
    const elapsed=(performance.now()-start)/1000;
    const frameData=data.frame,budget=res.cadence.median;
    const report={...res,seconds:elapsed,timings:Object.fromEntries(Object.entries(data).map(([k,v])=>[k,Array.isArray(v)?stats(v):v])),
      frames:{fps:1000*frameData.length/frameData.reduce((s,x)=>s+x,0),
      delayed:frameData.filter(x=>x>1.5*budget).length,missedSlots:frameData.reduce((s,x)=>s+Math.max(0,Math.round(x/budget)-1),0)},
      resources:{cpuPct:stats(cpu),rssMiB:stats(rss),heapMiB:stats(heap),nodes:stats(nodes),layoutMsPerSec:stats(layout),scriptMsPerSec:stats(script),
      heapEndMinusStart:heap.at(-1)-heap[0],rssEndMinusStart:rss.at(-1)-rss[0],samples:longRun.length},
      errors:b.events,externalRequests:[...b.requests].filter(url=>!url.startsWith('http://127.0.0.1:')&&!url.startsWith('data:')).length};
    writeFileSync(join(dir,label+'.json'),JSON.stringify(report,null,2)+'\n');
    writeFileSync(join(dir,label+'-raw.json'),JSON.stringify({data,longRun}));
    return report;
  }
  while(res.visits<minimum||performance.now()-start<duration){
    const i=res.visits;
    const next=Math.min(sizes.length-1,Math.floor((i%minimum)*sizes.length/minimum));
    if(next!==index){
      index=next;
      const [width,height]=sizes[index];
      if(index===0)await send('Emulation.clearDeviceMetricsOverride');
      else await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
      await delay(120);
      await check('innerWidth==='+width+'&&innerHeight==='+height);
    }
    const vp=sizes[index].join('x');
    const keys=i%2===0;
    await action('preset/dim');
    await action('fix');
    await action('fix');
    await action('preset/clip');
    await action('fix');
    await action('preset/normal');
    if(await js("!!bench.get('details')"))await action('details');
    await d.drag(i%2?'exposure':'warmth');res.sweeps++;
    await action('preset/normal');
    await action('compare');
    await action('next',keys?'Enter':null,true);
    await action('vote/A1',keys?'1':null,true);
    await action('guess/down',keys?'2':null,true);res.rapid++;res.lights++;
    await action('next',keys?'Enter':null);
    await action('vote/P2',keys?'2':null);
    await action('goto/balance');
    await action('hint');
    await d.drag(['lamp','gain/0','gain/1','gain/2'][i%4]);res.sweeps++;
    await action('retry');
    await action('tab/report');
    await action('bet/no',keys?'2':null);
    await check('document.querySelector("#figure").textContent.includes("73.1%")');
    await action('subset');
    await check('document.querySelector("#figure").textContent.includes("92.6%")');
    await action('subset');
    await action('condition/dark');
    await action('bet/yes');
    await action('tab/mirror',null,true);
    await action('tab/balance',null,true);
    await action('tab/model');
    await action('reset',keys?'Escape':null);res.resets++;
    res.visits++;

    res.viewports[vp]=(res.viewports[vp]||0)+1;
    await sample();
    if(res.visits===minimum)await snapshot(o.name+'-matched');
    if(res.visits%50===0)await snapshot(o.name+'-progress');
    if(res.visits%10===0||res.visits===1){
      console.log(o.name,res.visits,'visits',((performance.now()-start)/1000).toFixed(1),'seconds',vp);
      save();
    }
  }
  const report=await snapshot(o.name);
  console.log(report.timings,report.frames,report.resources);
}catch(e){res.failed=e.message;save();throw e}
finally{await closeServer();await b.close()}
