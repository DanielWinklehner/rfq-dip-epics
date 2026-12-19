// A record the registry marks invalid_at_rest (T38) counts for no alarm and is
// "quiet" while INVALID.
//   docker run --rm -v "$PWD/RAS/mist2/ReactApp/src:/t/src:ro" -w /t mist2ras-node-cache \
//     sh -c 'ln -s /ReactApp/node_modules node_modules && npx vitest run --config /dev/null src/alarm/quiet.test.js'
import { describe, expect, test } from "vitest";
import { alarmPvs, countsForAlarm, devices, pvInfo } from "../registry";
import { displayText, quietState, worst } from "./severity";

describe("invalid_at_rest", () => {
  test("the registry marks some read records invalid_at_rest, and no alarm list holds one", () => {
    const marked = Object.values(devices).flatMap((d) =>
      Object.keys(d.pvs).filter((name) => d.pvs[name].invalid_at_rest && !d.pvs[name].internal)
    );
    expect(marked.length).toBeGreaterThan(0);
    const counted = Object.keys(devices).flatMap((id) => alarmPvs(id));
    expect(counted.filter((name) => pvInfo(name).invalid_at_rest)).toEqual([]);
    for (const name of marked) expect(countsForAlarm(pvInfo(name))).toBe(false);
  });
  test("a read record without the mark still counts", () => {
    expect(countsForAlarm({ access: "r" })).toBe(true);
    expect(countsForAlarm({ access: "r", invalid_at_rest: "no source" })).toBe(false);
  });
  test("quiet only while INVALID: other states as for every record", () => {
    expect(quietState("invalid", "why")).toBe("quiet");
    for (const s of ["ok", "minor", "major", "disconnected"]) expect(quietState(s, "why")).toBe(s);
    expect(quietState("invalid", undefined)).toBe("invalid");
  });
  test("quiet shows a neutral word, no marker, and ranks as ok", () => {
    expect(displayText("quiet", "nan Hz")).toBe("no value");
    expect(displayText("invalid", "nan Hz")).toBe("INVALID");
    expect(worst(["quiet", "ok"])).toBe("ok");
    expect(worst(["quiet", "major"])).toBe("major");
  });
});
