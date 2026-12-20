// Standard Node.js only. Run with node --test tests/engine.test.cjs.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const file = path.join(__dirname, "../../src/chromamirror/lab/static/engine.js");
const CM = require(file);

function apply(s, action, value) {
  assert.equal(CM.act(s, action, value), true, action + " rejected");
}
function reject(s, action, value) {
  const old = JSON.stringify(s);
  assert.equal(CM.act(s, action, value), false, action + " should not be allowed");
  assert.equal(JSON.stringify(s), old);
}

test("loads without DOM, storage, modules or timer dependencies", () => {
  const scope = vm.createContext({});
  vm.runInContext(fs.readFileSync(file, "utf8"), scope);
  assert.equal(vm.runInContext("CM.create().phase", scope), "first");
  const a = CM.create();
  const b = CM.create();
  a.stock.pop();
  a.gains[0] = 107;
  assert.deepEqual(b, CM.create());
});

test("all 64 response paths switch only the lamp with the second tag locked", () => {
  const choices = ["A1", "P1", "tie", "skip"];
  for (const first of choices) for (const guess of ["up", "down", "same", "skip"]) {
    for (const last of choices) {
      const s = CM.create();
      const see = (phase, id, warm) => {
        assert.equal(s.phase, phase);
        assert.deepEqual(CM.now(s), { id, warm });
      };
      see("first", "A1", false);
      apply(s, "next");
      see("vote1", "P1", false);
      apply(s, "vote", first);
      see("predict", "P1", false);
      apply(s, "guess", guess);
      see("second", "P1", true);
      apply(s, "next");
      see("vote2", "A1", true);
      apply(s, "vote", last);
      see("result", "A1", true);
      assert.deepEqual([s.first, s.guess, s.last], [first, guess, last]);
      apply(s, "again");
      assert.deepEqual(s, { ...CM.create(), pair: ["A1", "S1"], counter: 1 });
      reject(s, "again");
    }
  }
});

test("immediate actions are accepted but stale inputs never skip a step", () => {
  const s = CM.create();
  reject(s, "again");
  reject(s, "vote", "P1");
  reject(s, "guess", "down");
  apply(s, "next");
  reject(s, "next");
  reject(s, "vote", "S1");
  apply(s, "vote", "P1");
  reject(s, "vote", "A1");
  reject(s, "guess", "P1");
  apply(s, "guess", "down");
  reject(s, "guess", "down");
  apply(s, "next");
  reject(s, "next");
  apply(s, "vote", "A1");
  reject(s, "vote", "P1");
  assert.equal(s.first, "P1");
  assert.equal(s.last, "A1");
});

test("all inventories, both viewing orders and wraparound", () => {
  const stock = ["A1", "P1", "S1", "W1", "A2", "P2", "S2", "W2"];
  for (let n=2; n<=8; n++) {
    const ids = stock.slice(0,n);
    const s = CM.create();
    apply(s,"stock",ids);
    const pairs = ids.flatMap((a,i) => ids.slice(i+1).map(b => [a,b]));
    for (const p of [...pairs, ...pairs.map(([a,b])=>[b,a])]) {
      assert.deepEqual(s.pair,p);
      apply(s,"reset");
    }
    assert.deepEqual(s.pair,pairs[0]);
  }
});

test("setup validates tag IDs, deep copies settings and clears answers", () => {
  const s=CM.create();
  apply(s,"next");
  apply(s,"vote","P1");
  for (const ids of [[],["A1"],["A1","A1"],["Q1","S1"],null,"A1","ABC",["S2",, "A2"]]) {
    reject(s,"stock",ids);
  }
  const stock=["W2","A2"];
  apply(s,"stock",stock);
  stock.pop();
  assert.deepEqual(s,{...CM.create(),stock:["W2","A2"],pair:["W2","A2"]});
});

test("tab switching preserves an active visit and blocks stray mirror keys", () => {
  const s=CM.create();
  apply(s,"next");
  for (const tab of ["model","setup","balance"]) {
    apply(s,"tab",tab);
    reject(s,"vote","P1");
    reject(s,"next");
    assert.equal(s.phase,"vote1");
  }
  apply(s,"tab","mirror");
  apply(s,"vote","P1");
  assert.equal(s.first,"P1");
});

test("a station reset clears every stage, tab, gain, light and model selection", () => {
  const steps = [["next"],["vote","P1"],["guess","up"],["next"],["vote","A1"]];
  for (let n=0;n<=steps.length;n++) {
    const s=CM.create();
    for (const args of steps.slice(0,n)) apply(s,...args);
    apply(s,"tab","model");
    apply(s,"condition","blue");
    apply(s,"tab","balance");
    apply(s,"gain",[2,142]);
    apply(s,"light",83);
    apply(s,"reset");
    assert.deepEqual(s,{...CM.create(),counter:1,pair:["A1","S1"]});
  }
});

test("RGB interpolation, clipping, hex parsing and channel rounding", () => {
  assert.deepEqual(CM.rgb("#A0A0A0",0),[160,160,160]);
  assert.deepEqual(CM.rgb("a0a0a0",50),[166,155,139]);
  assert.deepEqual(CM.rgb("#A0A0A0"),[173,150,118]);
  assert.deepEqual(CM.rgb("#FFFFFF"),[255,240,189]);
  assert.deepEqual(CM.rgb("#F5BB35"),[255,176,39]);
  assert.deepEqual(CM.rgb("#000000"),[0,0,0]);
  assert.throws(()=>CM.rgb("#xxx"),TypeError);
  assert.throws(()=>CM.rgb("#a0a0a0",NaN),TypeError);
});

test("full-warm balance can be solved and recalibrated without a neutral-light shortcut", () => {
  const s=CM.create();
  const gains=(values)=>values.forEach((v,i)=>apply(s,"gain",[i,v]));
  assert.deepEqual(CM.reading(s),{source:[173,150,118],corrected:[173,150,118],error:42,solved:false});
  apply(s,"light",0);
  assert.equal(CM.reading(s).error,0);
  assert.equal(CM.reading(s).solved,false);
  apply(s,"light",100);
  gains([165,165,165]);
  assert.equal(CM.reading(s).corrected[0],255);
  gains([92,107,136]);
  assert.deepEqual(CM.reading(s),{source:[173,150,118],corrected:[159,161,160],error:1,solved:true});
  gains([92,107,134]);
  assert.equal(CM.reading(s).error,2);
  assert.equal(CM.reading(s).solved,true);
  gains([92,107,133]);
  assert.equal(CM.reading(s).error,3);
  assert.equal(CM.reading(s).solved,false);
  for (let v=0;v<=100;v++) {
    apply(s,"light",v);
    gains(CM.reading(s).source.map(c=>Math.round(16000/c)));
    assert.equal(CM.reading(s).solved,v>=75);
  }
  apply(s,"retry");
  assert.deepEqual(s,CM.create());
});

test("invalid commands never mutate state", () => {
  const s=CM.create();
  for (const a of [[0,64],[4,90],[1,166],[1,100.5],["0",100],[],[1],null]) reject(s,"gain",a);
  for (const v of [-1, NaN, "12", 101, false, -2.9, Infinity]) reject(s,"light",v);
  for (const v of ["__proto__", "constructor", "missing", undefined, null, []]) {
    reject(s,"condition",v);
    reject(s,"tab",v);
    reject(s,v);
  }
});

test("all six CP03 conditions preserve rejected repeats and denominator", () => {
  const s=CM.create();
  const counts = {bright:[413,33,119],dark:[531,34,0],red:[520,36,9],
                  blue:[537,28,0],left:[507,58,0],right:[505,60,0]};
  assert.deepEqual(Object.keys(CM.model),Object.keys(counts));
  for (const [id,expected] of Object.entries(counts)) {
    apply(s,"condition",id);
    const d=CM.model[s.condition];
    assert.deepEqual([d.same,d.changed,d.rejected],expected);
    assert.equal(d.same+d.changed+d.rejected,565);
    assert.ok(d.label.length>0);
  }
});
