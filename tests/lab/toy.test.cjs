const {test} = require("node:test");
const assert = require("node:assert/strict");
const Toy = require("../../src/chromamirror/lab/static/toy.js");
const CM = require("../../src/chromamirror/lab/static/engine.js");

const palette = {
  A1: "#AC5235", P1: "#F5BB35", S1: "#829ED0", W1: "#066257",
  A2: "#777E43", P2: "#FA765B", S2: "#B986AB", W2: "#9C1257"
};
const ids = Object.keys(palette);

test("Neutral anchors have their own IDs, using only RGB as classifier input", () => {
  for (const id of ids) {
    const rgb = CM.rgb(palette[id], 0);
    const hit = Toy.predict(rgb);
    assert.equal(hit.id, id);
    assert.ok(hit.score > 0.98 && hit.score <= 1);
    for (const fix of [false, true]) {
      assert.deepEqual(Toy.camera(id, 100, 0, fix), {
        rgb, raw: rgb, reference: [160,160,160], clipped: false, ...hit
      });
    }
  }
});

test("Warmth uses the same lamp curve and gray reference as Mirror Lab", () => {
  for (const id of ids) for (let warm=0; warm<=100; ++warm) {
    const view = Toy.camera(id, 100, warm, false);
    assert.deepEqual(view.raw, CM.rgb(palette[id], warm));
    assert.deepEqual(view.reference, CM.rgb("#A0A0A0", warm));
  }
});

test("Dimming coral produces a confidently wrong prediction that the gray card rescues", () => {
  const dim = Toy.camera("P2", 65, 0, false);
  assert.deepEqual(dim.rgb, [163,77,59]);
  assert.deepEqual(dim.reference, [104,104,104]);
  assert.equal(dim.clipped, false);
  assert.equal(dim.id, "A1");
  assert.ok(dim.score > .99);
  const fixed = Toy.camera("P2", 65, 0, true);
  assert.deepEqual(fixed.raw, dim.raw);
  assert.deepEqual(fixed.rgb, [251,118,91]);
  assert.equal(fixed.id, "P2");
});

test("Severe overexposure clips the source and the gray card, defeating correction", () => {
  const bright = Toy.camera("P2", 190, 0, false);
  assert.deepEqual(bright.reference, [255,255,255]);
  assert.deepEqual(bright.raw, [255,224,173]);
  assert.equal(bright.clipped, true);
  assert.equal(bright.id, "P1");
  const fixed = Toy.camera("P2", 190, 0, true);
  assert.deepEqual(fixed.rgb, [160,141,109]);
  assert.equal(fixed.id, "P1");
  assert.equal(fixed.clipped, true);
  assert.equal(Toy.camera("P2", 100, 0, false).id, "P2");
});

test("Clipping can also make gray-card correction harmful even if the gray card itself is intact", () => {
  const bright = Toy.camera("P1", 140, 0, false);
  assert.equal(bright.clipped, true);
  assert.deepEqual(bright.reference, [224,224,224]);
  assert.equal(bright.id, "P1");
  assert.equal(Toy.camera("P1", 140, 0, true).id, "A2");
});

test("Exposure, lamp and manual correction always feed the actual displayed RGB to the network", () => {
  for (const id of ids) for (const e of [35,50,65,99,105,123,140,160,190])
  for (const warm of [0,28,65,99,100]) for (const fix of [true, false]) {
    const result = Toy.camera(id, e, warm, fix);
    assert.equal(result.clipped, [...result.raw,...result.reference].includes(255));
    const {rgb, score, id: predicted} = result;
    assert.deepEqual(Toy.predict(rgb), {id:predicted,score});
    assert.ok(ids.includes(predicted));
    assert.ok(score >= 1/8 && score <= 1);
    const applied = fix ? result.raw.map((x, i) =>
      Math.min(255, Math.round(x*160/result.reference[i]))) : result.raw;
    assert.deepEqual(rgb, applied);
  }
});

test("Invalid sensor inputs cannot produce pseudo-results", () => {
  for (const bad of [null, [0,0,256], [-1,3,7], [3.6,8,101], [0,0], new Array(3)])
    assert.throws(() => Toy.predict(bad), RangeError);
  for (const args of [["A3"],["__proto__"],["A1",34],["A1",191],["P2",100,-5],
                      ["P2",60,101],["P2",65,0,"false"]])
    assert.throws(() => Toy.camera(...args), RangeError);
});
