// Run the portable file with network emulation offline and real Chrome input events.
import assert from 'node:assert/strict';
import {writeFileSync,mkdirSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {browser,delay} from './chrome.mjs';
import {probe,driver} from './input.mjs';

const dir='runs/cp041';
mkdirSync(dir,{recursive:true});
const b=await browser();
const {send,evaluate:js}=b;
const {key,clickAt,locate,drag}=driver(b);
const seen=new Set(), shots=[],issues=[];
const shot=async name=>{
  await delay(205);
  await b.screenshot(dir+'/'+name+'.png');shots.push(name);
};
const text=async id=>js('document.getElementById('+JSON.stringify(id)+').textContent');
const press=async id=>{
  const pos=await locate(id);
  await clickAt(pos);seen.add(id);
};
const on=async id=>assert.equal(await js('!!bench.get('+JSON.stringify(id)+')?.getClientRects().length'),true,id);
const screen=async id=>assert.equal(await js('document.querySelector("main section:not([hidden])").id'),id);
const model=async id=>assert.match(await text('prediction'),new RegExp(id));
const resize=async(width,height)=>{
  await send('Emulation.setDeviceMetricsOverride',{width,height,mobile:false,deviceScaleFactor:1});
  await delay(70);
};
async function checkLayout(){
  await delay(190);
  const result=await js(`(()=>{
    const issues=[];
    for(const n of document.querySelectorAll('[data-op]')){
      if(!n.getClientRects().length)continue;
      const r=n.getBoundingClientRect(),id=n.dataset.op;
      if(r.left<0||r.right>innerWidth+1||r.bottom>innerHeight+1||r.top<0)issues.push([id,'bounds',Math.round(r.bottom)]);
      if(n.scrollWidth>n.clientWidth+2)issues.push([id,'overflow']);
      if(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)?.closest('[data-op]')!==n)issues.push([id,'hit']);
    }
    return [innerWidth,innerHeight,document.querySelector('main section:not([hidden])').id,issues];
  })()`);
  if(result[3].length)issues.push(result);
}
const report={version:b.version,issues,shots};
try{
  await send('Network.emulateNetworkConditions',{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});
  const file=pathToFileURL('ChromaMirror.html').href;
  await b.navigate(file);
  const install=()=>js('('+probe.toString()+')()');
  await install();
  report.display=await js('[screen.width,screen.height,innerWidth,innerHeight,devicePixelRatio,document.visibilityState,document.hasFocus()]');
  await screen('model');await model('P2');await checkLayout();
  await key('Tab');
  assert.equal(await js('document.activeElement.dataset.op'),'tab/model');
  await key('Tab');assert.equal(await js('document.activeElement.dataset.op'),'tab/mirror');await key(' ');await screen('mirror');await key('Escape');
  await resize(1440,900);await shot('challenge');
  await press('preset/dim');await model('A1');assert.equal(await text('confidence'),'99.97%');await shot('dim');
  await press('fix');await model('P2');await shot('corrected');
  await press('fix');await model('A1');await press('preset/clip');await model('P1');
  await press('fix');await model('P1');await press('details');await checkLayout();await shot('clipping');
  await press('preset/normal');await model('P2');
  for(const id of ['exposure','warmth']){await drag(id);seen.add(id)}
  await press('details');await press('preset/normal');
  for(let i=0;i<8;i++)await press('newtag');
  await model('P2');await press('compare');await screen('mirror');await shot('cloth');
  await press('next');await on('vote/A1');await shot('preference');
  const overlap=await locate('vote/A1');
  await clickAt(overlap);seen.add('vote/A1');await clickAt(overlap,2);
  await on('guess/up');await shot('predict');
  await key('2',6);await on('next');await shot('warm');
  await key('Enter',5);await on('vote/P2');await press('vote/P2');await on('again');
  await shot('palette');await press('again');await press('next');
  await press('vote/tie');await press('guess/skip');await press('next');await press('vote/skip');
  assert.ok(await js('document.getElementById("save").hidden'));await shot('pass');
  await press('goto/balance');await press('hint');await press('hint');
  for(const id of ['lamp','gain/0','gain/1','gain/2']){await drag(id);seen.add(id)}
  await press('retry');await shot('balance');
  for(const [i,n] of [92,107,136].entries()){
    await clickAt(await locate('gain/'+i));
    await key('Home');
    await key('ArrowRight',n-66);
    await delay(55);
    assert.equal(await js('Number(bench.get("gain/'+i+'").value)'),n);
  }
  await on('goto/model');await shot('solved');await press('goto/model');
  await press('tab/report');await press('bet/no');await shot('all');
  assert.match(await text('fraction'),/413 of 565.*73.1%/);
  await press('subset');assert.match(await text('fraction'),/413 of 446.*92.6%/);await shot('usable');
  await press('subset');await press('bet/reset');await press('bet/yes');
  for(const k of ['left','right','red','dark','blue','bright']){
    await press('condition/'+k);await press('bet/skip');
    if(k==='red'){await press('subset');assert.match(await text('fraction'),/93.5%/)}
  }
  await press('tab/setup');await shot('setup');
  await press('presetStock/four');await press('presetStock/all');
  for(const k of ['A1','P1','S1','W1','A2','P2','S2','W2'])await press('stock/'+k);
  assert.ok(await js('bench.get("apply").hidden'));
  await press('stock/P2');await press('stock/A1');await press('apply');
  for(const prediction of ['up','down','same','skip']){
    await press('next');await press('vote/P2');await press('guess/'+prediction);await press('next');await press('vote/A1');await press('again');
  }
  await press('next');await key('2');await press('tab/model');await press('tab/mirror');await on('guess/down');
  await press('reset');await screen('model');await model('P2');
  await press('tab/setup');assert.equal(await js('document.querySelectorAll("#inventory [aria-pressed=true]").length'),2);
  await press('tab/model');await press('preset/dim');await send('Page.reload',{ignoreCache:true});
  await delay(440);await install();await screen('model');await model('P2');
  await press('tab/setup');assert.equal(await js('document.querySelectorAll("#inventory [aria-pressed=true]").length'),8);
  await press('reset');
  for(const [w,h] of [[1280,800],[1366,768],[1440,900],[1920,1080],report.display.slice(0,2)]){
    await resize(w,h);
    await checkLayout();await press('details');await checkLayout();await press('details');
    for(const id of ['mirror','balance','report','setup','model']){await press('tab/'+id);await checkLayout()}
  }
  await send('Emulation.clearDeviceMetricsOverride');
  await press('reset');
  for(const tag of ['A1','P1','S1','W1','A2','P2','S2','W2']){
    const other=tag==='A1'?'W1':'A1';
    await press('tab/setup');
    await press('presetStock/all');
    for(const id of ['A1','P1','S1','W1','A2','P2','S2','W2']){
      if(id!==tag&&id!==other)await press('stock/'+id);
    }
    await press('apply');await press('next');await press('vote/tie');
    await press('guess/down');await press('next');await press('vote/'+tag);
    const canvas=await js('document.getElementById("qr").toDataURL()');
    writeFileSync(dir+'/qr-'+tag+'.png',Buffer.from(canvas.split(',')[1],'base64'));
    await press('reset');
    assert.equal(await js('document.getElementById("choice-b").textContent'), '');
  }
  await press('tab/setup');await press('presetStock/all');await press('apply');await press('reset');
  await press('preset/dim');await model('A1');
  report.controls=[...seen].sort();
  report.errors=b.events;
  report.externalRequests=[...b.requests].filter(s=>s!==file&&!s.startsWith('data:')).length;
  console.log('Passed controls',seen.size,'layout issues',JSON.stringify(issues));
  if(!process.argv.includes('--quick')){
    const start=performance.now();
    console.log('Waiting for actual 120 s inactivity expiry');
    await delay(119000);await model('A1');
    while(performance.now()-start<123000 && !((await text('prediction')).startsWith('P2')))await delay(80);
    await model('P2');report.idleSeconds=(performance.now()-start)/1000;
  }
  assert.deepEqual(b.events,[]);assert.equal(report.externalRequests,0);
  assert.deepEqual(issues,[]);
  console.log('Offline verification passed',report.idleSeconds ? 'Idle reset in '+report.idleSeconds+' s' : '(idle check skipped)');
}catch(error){report.failure=error.message;throw error}
finally{
  writeFileSync(dir+(process.argv.includes('--quick')?'/quick.json':'/verify.json'),JSON.stringify(report,null,2)+'\n');
  await b.close();
}
