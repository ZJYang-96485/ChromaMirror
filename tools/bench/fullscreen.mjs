// Exercise a real native Chrome window. Never modify an existing user window.
import {browser,delay} from './chrome.mjs';
import {pathToFileURL} from 'node:url';
import {writeFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {driver,probe} from './input.mjs';
const b=await browser();
const {send,evaluate:js}=b;
const input=driver(b);
const report={};
try{
  await b.navigate(pathToFileURL('ChromaMirror.html').href);
  await js('('+probe.toString()+')()');
  const {windowId}=await send('Browser.getWindowForTarget',{targetId:b.targetId},null);
  const state=async()=>({
    ...await js('({enabled:document.fullscreenEnabled,fullscreen:!!document.fullscreenElement,focused:document.hasFocus(),visibility:document.visibilityState,view:[innerWidth,innerHeight],error:window.fullscreenFailure})'),
    native:(await send('Browser.getWindowBounds',{windowId},null)).bounds.windowState
  });
  report.before=await state();
  await js(`document.addEventListener("click",()=>document.documentElement.requestFullscreen().catch(e=>window.fullscreenFailure=e.message),{once:true})`);
  await input.click('reset');await delay(2000);
  report.after=await state();
  if(!report.after.fullscreen && report.after.native!=='fullscreen'){
    await send('Browser.setWindowBounds',{windowId,bounds:{windowState:'fullscreen'}},null).catch(e=>{report.windowError=e.message});
    await delay(2000);report.fallback=await state();
  }
  assert.equal((report.fallback || report.after).native,'fullscreen');
  await input.click('preset/dim');
  report.correct=await js('document.getElementById("prediction").textContent.includes("Terracotta")');
  assert.ok(report.correct);
  await input.click('fix');await delay(250);
  assert.ok(await js('document.getElementById("prediction").textContent.includes("Coral")'));
  await b.screenshot('runs/cp041/full.png');
  await input.click('reset');
  assert.ok(await js('bench.get("preset/normal").getAttribute("aria-pressed")==="true"'));
  if(report.after.fullscreen)await js('document.exitFullscreen().then(()=>true)');
  else if(report.fallback?.native==='fullscreen')await send('Browser.setWindowBounds',{windowId,bounds:{windowState:'normal'}},null);
  await delay(900);
  console.log(report);
}finally{
  writeFileSync('runs/cp041/fullscreen.json',JSON.stringify(report,null,2));
  await b.close();
}
