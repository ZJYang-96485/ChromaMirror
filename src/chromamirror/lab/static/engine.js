/* Offline exhibit state. No rendering, waiting, calls to devices or storage. */
const CM = (() => {
  "use strict";

  const starter = ["A1", "P1", "S1", "W1"];
  const tags = [...starter, "A2", "P2", "S2", "W2"];
  const tabs = ["mirror", "balance", "model", "report", "setup"];

  // CP03 MobileNetV3-Small, original crop. Rejected repeats stay in the
  // denominator of 565 originally usable validation images for each condition.
  const model = {
    bright: { label: "+0.5 EV", same: 413, changed: 33, rejected: 119 },
    dark:   { label: "−0.5 EV", same: 531, changed: 34, rejected: 0 },
    red:    { label: "Red gain", same: 520, changed: 36, rejected: 9 },
    blue:   { label: "Blue gain", same: 537, changed: 28, rejected: 0 },
    left:   { label: "8 px left", same: 507, changed: 58, rejected: 0 },
    right:  { label: "8 px right", same: 505, changed: 60, rejected: 0 }
  };
  for (const row of Object.values(model)) {
    if (row.same + row.changed + row.rejected !== 565) throw new Error("Invalid CP03 totals");
    Object.freeze(row);
  }
  Object.freeze(model);

  function pairAt(stock, count) {
    const pairs = [];
    for (let a = 0; a < stock.length; a++) {
      for (let b = a + 1; b < stock.length; b++) pairs.push([stock[a], stock[b]]);
    }
    const pair = pairs[count % pairs.length];
    return Math.floor(count / pairs.length) % 2 ? pair.reverse() : pair;
  }

  function initial(stock, counter) {
    return {
      tab: "mirror", stock: stock.slice(), counter, pair: pairAt(stock, counter),
      phase: "first", first: null, last: null, guess: null,
      gains: [100, 100, 100], light: 100, condition: "bright"
    };
  }
  function create() {
    return initial(starter, 0);
  }

  function now(s) {
    const second = ["vote1", "predict", "second"].includes(s.phase);
    return { id: s.pair[second ? 1 : 0], warm: ["second", "vote2", "result"].includes(s.phase) };
  }

  function inRange(v, low, high) {
    return Number.isInteger(v) && v >= low && v <= high;
  }

  // A successful action commits synchronously. Once the stage changes a second
  // press of the old action cannot cast another vote or advance the next stage.
  function act(s, action, value) {
    switch (action) {
      case "tab":
        if (!tabs.includes(value)) return false;
        s.tab = value;
        break;
      case "stock":
        if (!Array.isArray(value) || !inRange(value.length, 2, 8) ||
            new Set(value).size !== value.length || !Array.from(value).every(t => tags.includes(t))) return false;
        Object.assign(s, initial(value, 0));
        break;
      case "again":
        if (s.tab !== "mirror" || s.phase !== "result") return false;
        Object.assign(s, initial(s.stock, s.counter + 1));
        break;
      case "reset":
        Object.assign(s, initial(s.stock, s.counter + 1));
        break;
      case "next":
        if (s.tab !== "mirror" || !["first", "second"].includes(s.phase)) return false;
        s.phase = s.phase === "first" ? "vote1" : "vote2";
        break;
      case "vote":
        if (s.tab !== "mirror" || !["vote1", "vote2"].includes(s.phase) ||
            !(s.pair.includes(value) || value === "tie" || value === "skip")) return false;
        if (s.phase === "vote1") {
          s.first = value;
          s.phase = "predict";
        } else {
          s.last = value;
          s.phase = "result";
        }
        break;
      case "guess":
        if (s.tab !== "mirror" || s.phase !== "predict" ||
            !["up", "down", "same", "skip"].includes(value)) return false;
        s.guess = value;
        s.phase = "second";
        break;
      case "gain":
        if (!Array.isArray(value) || value.length !== 2 ||
            !inRange(value[0], 0, 2) || !inRange(value[1], 65, 165)) return false;
        s.gains[value[0]] = value[1];
        break;
      case "light":
        if (!inRange(value, 0, 100)) return false;
        s.light = value;
        break;
      case "retry":
        s.gains = [100, 100, 100];
        s.light = 100;
        break;
      case "condition":
        if (typeof value !== "string" || !Object.prototype.hasOwnProperty.call(model, value)) return false;
        s.condition = value;
        break;
      default:
        return false;
    }
    return true;
  }

  // CP04's illustrative RGB gains, interpolated from neutral to warm.
  // This models display-channel values rather than measured spectra.
  const byte = n => Math.max(0, Math.min(255, Math.round(n)));
  function rgb(hex, light = 100) {
    if (typeof hex !== "string" || !/^#?[0-9a-f]{6}$/i.test(hex)) {
      throw new TypeError("Expected a six-digit RGB color");
    }
    if (!Number.isFinite(light)) throw new TypeError("Expected a numeric lamp setting");
    const amount = Math.max(0, Math.min(light, 100));
    const digits = hex.slice(-6);
    return [8, -6, -26].map((gain, i) => {
      const before = parseInt(digits.slice(2 * i, 2 * i + 2), 16);
      return byte(before * (10000 + gain * amount) / 10000);
    });
  }

  function reading(s) {
    const source = rgb("#A0A0A0", s.light);
    const corrected = source.map((v, i) => byte(v * s.gains[i] / 100));
    const error = Math.max(...corrected.map(v => Math.abs(v - 160)));
    return { source, corrected, error, solved: s.light >= 75 && error <= 2 };
  }

  return Object.freeze({ create, act, now, rgb, reading, model });
})();

if (typeof module !== "undefined" && module.exports) module.exports = CM;
