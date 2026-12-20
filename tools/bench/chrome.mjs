// A new, visible Chrome profile. CDP travels on inherited pipes, never a listening port.
import {spawn} from 'node:child_process';
import {mkdtempSync,rmSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';

export {delay};
export async function browser(){
  const profile=mkdtempSync(join(tmpdir(),'chromamirror-bench-'));
  const chrome=spawn(process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',[
    '--user-data-dir='+profile,'--remote-debugging-pipe','--no-first-run','--no-default-browser-check',
    '--disable-backgrounding-occluded-windows','--disable-renderer-backgrounding','--disable-background-timer-throttling',
    '--disable-background-networking','--disable-sync','--disable-component-update','--disable-extensions',
    '--disable-default-apps','--disable-features=Translate,MediaRouter,OptimizationHints','--window-size=1280,895',
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','about:blank'
  ],{stdio:['ignore','ignore','pipe','pipe','pipe']});
  let counter=0,buffer='',session,log='',onLoad;
  const inflight=new Map(),events=[],requests=new Set();
  chrome.stderr.on('data',chunk=>{log=(log+chunk).slice(-900)});
  chrome.stdio[4].setEncoding('utf8');
  chrome.stdio[4].on('data',data=>{
    const pieces=(buffer+data).split('\0');
    buffer=pieces.pop();
    for(const piece of pieces){
      const {id,error,result,method,params}=JSON.parse(piece);
      if(method==='Page.loadEventFired')onLoad?.();
      if(id && inflight.has(id)){
        const [resolve,reject,timer]=inflight.get(id);
        clearTimeout(timer); inflight.delete(id);
        if(error) reject(Error(error.message)); else resolve(result);
      }
      if(method==='Network.requestWillBeSent')requests.add(params.request.url);
      if(method==='Runtime.exceptionThrown'||method==='Inspector.targetCrashed')events.push(params.exceptionDetails?.exception?.description||method);
    }
  });
  chrome.on('exit',()=>{for(const [,reject,timer] of inflight.values()){clearTimeout(timer);reject(Error('Chrome exited '+log))}inflight.clear()});
  const send=(method,params={},sessionId=session)=>new Promise((resolve,reject)=>{
    const id=++counter;
    const timer=setTimeout(()=>{inflight.delete(id);reject(Error('Timeout '+method+' '+log))},20000);
    inflight.set(id,[resolve,reject,timer]);
    chrome.stdio[3].write(JSON.stringify({id,method,params,sessionId:sessionId||undefined})+'\0');
  });
  async function close(){
    if(chrome.exitCode===null && !chrome.signalCode){
      const exited=once(chrome,'exit');
      await send('Browser.close',{},null).catch(()=>{});
      await Promise.race([exited,delay(3000,null,{ref:false})]);
    }
    if(chrome.exitCode!==null||chrome.signalCode)rmSync(profile,{force:true,recursive:true});
  }
  try{
    const version=await send('Browser.getVersion');
    const {targetId}=(await send('Target.getTargets')).targetInfos.find(t=>t.type==='page') || await send('Target.createTarget',{url:'about:blank'});
    session=(await send('Target.attachToTarget',{targetId,flatten:true})).sessionId;
    await Promise.all(['Page','Runtime','Network','Performance'].map(d=>send(d+'.enable')));
    await send('Page.bringToFront');
    const evaluate=async expression=>{
      const {result,exceptionDetails}=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
      if(exceptionDetails)throw Error(exceptionDetails.exception?.description||exceptionDetails.text);
      return result.value;
    };
    async function navigate(url){
      // Only recognize complete protocol messages. Pipe chunks can split a method name.
      let timer;
      const loaded=new Promise((resolve,reject)=>{
        onLoad=resolve;
        timer=setTimeout(()=>reject(Error('load timeout')),10000);
      });
      try{
        await Promise.all([send('Page.navigate',{url}),loaded]);
      }finally{clearTimeout(timer);onLoad=undefined}
      if(!await evaluate("!!document.querySelector('[data-op=compare]')"))throw Error("Exhibit did not mount");
    }
    async function screenshot(path){
      const {data}=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});
      writeFileSync(path,Buffer.from(data,'base64'));
    }
    return {send,evaluate,navigate,close,screenshot,version:version.product,targetId,events,requests};
  }catch(error){await close();throw error}
}
