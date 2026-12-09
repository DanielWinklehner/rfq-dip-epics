// The value axis of a trend (T40): where it starts, the stored choice, the
// storage that is not there, the values a log axis does not draw, its ticks.
//   docker run --rm -v "$PWD/RAS/mist2/ReactApp/src:/t/src:ro" -w /t mist2ras-node-cache \
//     sh -c 'ln -s /ReactApp/node_modules node_modules && npx vitest run --config /dev/null src/'
import { describe, expect, test } from "vitest";
import { forgetScale, hasNonPositive, logRange, logTicks, positiveRange, readScale, scaleKey, startScale, writeScale } from "./trendScale";

// A storage as the browser's localStorage behaves.
const memory = (entries = {}) => {
  const map = new Map(Object.entries(entries));
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: (key) => map.delete(key),
    map,
  };
};
// One that throws on every access (blocked site data).
const throwing = {
  getItem: () => {
    throw new Error("SecurityError");
  },
  setItem: () => {
    throw new Error("QuotaExceededError");
  },
  removeItem: () => {
    throw new Error("SecurityError");
  },
};

describe("where a graph starts", () => {
  test("a unit that spans decades starts on log, without case", () => {
    for (const units of ["torr", "Torr", "mbar", "Pa"]) expect(startScale(units)).toBe("log");
  });
  test("every other unit, and none, starts linear", () => {
    for (const units of ["u", "x", "", undefined, null]) expect(startScale(units)).toBe("linear");
  });
  test("with nothing stored, the start", () => {
    expect(readScale(memory(), scaleKey("role_a", "torr"), "torr")).toBe("log");
    expect(readScale(memory(), scaleKey("role_b", "u"), "u")).toBe("linear");
  });
});

describe("the stored choice", () => {
  test("a stored choice wins over the start, both ways", () => {
    const key = scaleKey("role_a", "torr");
    expect(readScale(memory({ [key]: "linear" }), key, "torr")).toBe("linear");
    const other = scaleKey("role_b", "u");
    expect(readScale(memory({ [other]: "log" }), other, "u")).toBe("log");
  });
  test("one key per role and unit, the unit without case", () => {
    expect(scaleKey("role_a", "Torr")).toBe(scaleKey("role_a", "torr"));
    expect(scaleKey("role_a", "torr")).not.toBe(scaleKey("role_a", "mbar"));
    expect(scaleKey("role_a", "torr")).not.toBe(scaleKey("role_b", "torr"));
  });
  test("written, then read back; forgotten, the start again", () => {
    const storage = memory();
    const key = scaleKey("role_a", "torr");
    expect(writeScale(storage, key, "linear")).toBe(true);
    expect(readScale(storage, key, "torr")).toBe("linear");
    expect(forgetScale(storage, key)).toBe(true);
    expect(readScale(storage, key, "torr")).toBe("log");
  });
  test("a stored value that is neither of the two is ignored", () => {
    const key = scaleKey("role_a", "torr");
    for (const bad of ["lin", "LOG", "", "true", "{}"]) {
      expect(readScale(memory({ [key]: bad }), key, "torr")).toBe("log");
      expect(readScale(memory({ [key]: bad }), key, "u")).toBe("linear");
    }
  });
});

describe("storage that is not there or throws", () => {
  test("reading: the start", () => {
    const key = scaleKey("role_a", "torr");
    expect(readScale(throwing, key, "torr")).toBe("log");
    expect(readScale(null, key, "torr")).toBe("log");
    expect(readScale(undefined, key, "u")).toBe("linear");
  });
  test("writing and forgetting: false, no exception", () => {
    expect(writeScale(throwing, "k", "log")).toBe(false);
    expect(writeScale(null, "k", "log")).toBe(false);
    expect(forgetScale(throwing, "k")).toBe(false);
  });
});

describe("values a log axis does not draw (E5)", () => {
  test("a zero or a negative value in any line", () => {
    expect(hasNonPositive([[1e-6, 2e-6], [0]])).toBe(true);
    expect(hasNonPositive([[3, -0.001, 4]])).toBe(true);
  });
  test("positive values only, the ends of a line (null) and NaN do not count", () => {
    expect(hasNonPositive([[1e-6, null, 2e-6], [5]])).toBe(false);
    expect(hasNonPositive([[NaN, 1]])).toBe(false);
    expect(hasNonPositive([[], []])).toBe(false);
    expect(hasNonPositive([])).toBe(false);
  });
  test("the positive range", () => {
    expect(positiveRange([[0, 2e-6, null], [5, -1]])).toEqual([2e-6, 5]);
    expect(positiveRange([[0, -1, null]])).toBe(null);
  });
});

describe("the range a log axis shows before plotly has drawn", () => {
  test("the decades of the positive ends, padded about 5 % each side", () => {
    const [low, high] = logRange([[1e-6, 0, null], [10]]);
    expect(low).toBeCloseTo(-6.35, 5);
    expect(high).toBeCloseTo(1.35, 5);
  });
  test("no positive value: none", () => {
    expect(logRange([[0, -1, null]])).toBe(null);
  });
});

describe("the ticks of a log axis on the range it shows (E4)", () => {
  test("seven decades in a graph of 260 px: a labelled tick at every decade", () => {
    const axis = logTicks([-6.2, 1.3], 260);
    expect(axis).toMatchObject({ tickmode: "linear", tick0: 0, dtick: 1 });
    expect(axis.minor).toBeUndefined();
  });
  test("too wide for the height: every second decade, then every fourth", () => {
    // -10 .. 3: 14 decades; 220 px: room for 8 labels, 120 px: for 3
    expect(logTicks([-10.2, 3.2], 220).dtick).toBe(2);
    expect(logTicks([-10.2, 3.2], 120).dtick).toBe(4); // -8, -4, 0
  });
  test("three decades or fewer: unlabelled lines at 2..9 between the decades", () => {
    const axis = logTicks([Math.log10(2e-6), Math.log10(9e-4)], 260);
    expect(axis.dtick).toBe(1);
    expect(axis.minor.tickvals).toEqual(expect.arrayContaining([2e-6, 5e-5, 9e-4]));
    expect(axis.minor.tickvals.every((v) => !Number.isInteger(Math.log10(v)))).toBe(true);
  });
  test("a zoom into part of a decade, on a graph that holds 760 too: plotly's own ticks", () => {
    const axis = logTicks([Math.log10(3.7e-6), Math.log10(5e-6)], 260);
    expect(axis.tickmode).toBeUndefined();
    expect(axis.dtick).toBeUndefined();
    expect(axis.minor.tickvals).toEqual(expect.arrayContaining([4e-6, 5e-6]));
  });
  test("one decade boundary in view is not two: plotly's own ticks", () => {
    expect(logTicks([Math.log10(4e-6), Math.log10(3e-5)], 260).tickmode).toBeUndefined();
  });
  test("the shown range, not the lines: a zoom to two decades of a wide graph labels both", () => {
    expect(logTicks([-5.1, -3.9], 260)).toMatchObject({ tickmode: "linear", dtick: 1 });
  });
  test("no range or an empty one: nothing set", () => {
    expect(logTicks(null, 260)).toEqual({});
    expect(logTicks([2, 2], 260)).toEqual({});
  });
});
