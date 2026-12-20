"use strict";
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.resolve(__dirname,'../..');
const read=name=>fs.readFileSync(path.join(root,name),'utf8');
const {CM,Toy,Lab,FABRICS}=vm.runInNewContext(
  ['fabrics','engine','toy','controls'].map(name=>read('src/chromamirror/lab/static/'+name+'.js')).join('\n')+'\n;({CM,Toy,Lab,FABRICS})');
const act=(lab,id,v)=>assert.equal(Lab.activate(lab,id,v),true,id);
test('every displayed condition matches the original frozen-crop cohort',()=>{
  const source=JSON.parse(read('docs/cp03-metrics.json')).masked.conditions;
  assert.equal(Object.keys(CM.model).length,6);
  for(const [k,ref] of Object.entries({bright:'plus_half',dark:'minus_half',red:'red_gain',blue:'blue_gain',left:'left',right:'right'})){
    const fixed=source[ref].baseline.fixed, row=CM.model[k];
    assert.equal(fixed.n,565);
    for(const field of ['same','changed','rejected'])assert.equal(row[field],fixed[field],k+' '+field);
    assert.equal(row.same+row.changed+row.rejected,fixed.n);
  }
});
test('an entire guided visit keeps measurements, preferences and recorded tests independent',()=>{
  const lab=Lab.create();
  const infer=()=>Toy.camera(lab.game.tag,lab.game.exposure,lab.game.light,lab.game.fix);
  assert.equal(infer().id,'P2');
  for(const [id,expected] of [['preset/dim','A1'],['fix','P2'],['fix','A1'],['preset/clip','P1'],['fix','P1'],['preset/normal','P2']]){
    act(lab,id);
    assert.equal(infer().id,expected);
    if(id==='preset/dim')assert.equal((infer().score*100).toFixed(2),'99.97');
  }
  assert.equal(lab.game.stage,4);
  for(const action of ['compare','next','vote/A1','guess/down','next','vote/P2','goto/balance','hint'])act(lab,action);
  [92,107,136].forEach((value,i)=>act(lab,'gain/'+i,value));
  assert.ok(CM.reading(lab.s).solved);
  for(const id of ['tab/report','bet/no','subset','tab/mirror'])act(lab,id);
  assert.equal(lab.s.last,'P2');assert.equal(lab.s.first,'A1');assert.equal(lab.s.guess,'down');
  act(lab,'reset');assert.equal(lab.s.first,null);assert.equal(lab.s.last,null);
  assert.equal(lab.bet,null);assert.equal(lab.hint,false);assert.equal(lab.usable,false);
  assert.equal(infer().id,'P2');
});
test('stock restrictions and all keyboard options survive only as intended',()=>{
  const l=Lab.create();act(l,'tab/setup');act(l,'presetStock/four');
  for(const id of ['P1','W1','S1'])act(l,'stock/'+id);
  assert.equal(Lab.activate(l,'apply'),false);
  act(l,'stock/W2');act(l,'apply');act(l,'reset');act(l,'compare');
  assert.deepEqual(Array.from(l.s.pair),['W2','A1']);
  for(const k of ['Enter','3','4',' ','4'])act(l,Lab.shortcut(l,k));
  assert.equal(l.s.first,'tie');assert.equal(l.s.last,'skip');assert.equal(l.s.guess,'skip');
  assert.equal(Lab.activate(l,'vote/P1'),false);
});
test('standalone has all eight labels, no external scripts, sensors or persistence',()=>{
  const page=read('ChromaMirror.html');
  assert.equal(Object.keys(FABRICS).length,8);
  assert.doesNotMatch(page,/getUserMedia|localStorage|sessionStorage|indexedDB|fetch\(|XMLHttpRequest|WebSocket|https:\/\/|sendBeacon/);
  assert.match(page,/default-src 'none'/);
  assert.equal((page.match(/<script>/g)||[]).length,1);
});
