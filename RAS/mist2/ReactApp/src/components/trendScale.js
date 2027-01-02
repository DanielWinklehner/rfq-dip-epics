// The value axis of a trend (T40): linear or logarithmic, the operator's choice
// per kind of graph (its role and unit), remembered in the browser. The pure
// parts; Trend.jsx holds the switch and the state.
import { spansDecades } from "./fields/format";

export const scales = ["linear", "log"];

// Where a graph starts: logarithmic for a unit whose values span decades.
export const startScale = (units) => (spansDecades(units) ? "log" : "linear");

// The storage key of a kind of graph, from its role and its unit (units
// compared without case, as TrendSet groups them).
export const scaleKey = (role, units) => `mist2.trend.scale.${role}|${(units ?? "").toLowerCase()}`;

// The stored choice, or the start where there is none, it is not one of the
// two, or the storage is not there or throws.
export const readScale = (storage, key, units) => {
  try {
    const stored = storage?.getItem(key);
    if (scales.includes(stored)) return stored;
  } catch {
    // no storage (a private window, blocked site data): the start
  }
  return startScale(units);
};

// Stores a choice; false where the storage is not there or throws.
export const writeScale = (storage, key, scale) => {
  try {
    if (!storage) return false;
    storage.setItem(key, scale);
    return true;
  } catch {
    return false;
  }
};

// Removes a stored choice (the graph starts as by its unit again); false where it cannot.
export const forgetScale = (storage, key) => {
  try {
    if (!storage) return false;
    storage.removeItem(key);
    return true;
  } catch {
    return false;
  }
};

// Does any line hold a value a log axis cannot draw (zero or below)? The ends
// of a line (null) and values that are not numbers do not count.
export const hasNonPositive = (lines) =>
  lines.some((ys) => ys.some((y) => y !== null && Number.isFinite(y) && y <= 0));

// What a graph on a log axis says while it holds such values (E5).
export const notDrawnText = "values of zero or below are not drawn on the log axis";

// The positive range of the lines: [low, high], or null where there is no positive value.
export const positiveRange = (lines) => {
  let low = Infinity;
  let high = -Infinity;
  for (const ys of lines) {
    for (const y of ys) {
      if (y !== null && Number.isFinite(y) && y > 0) {
        if (y < low) low = y;
        if (y > high) high = y;
      }
    }
  }
  return high > 0 ? [low, high] : null;
};

// Pixels a labelled tick needs on the value axis (11 px labels), and what of a
// graph's height is not its plot area (margins, the time axis, the legend).
export const tickPitch = 20;
export const notPlot = 60;

// The range a log axis shows of the lines before plotly has drawn them: the
// decades (log10) of their positive ends, padded as plotly's autorange pads
// them (about 5 % each side); null without a positive value.
export const logRange = (lines) => {
  const range = positiveRange(lines);
  if (!range) return null;
  const [low, high] = range.map(Math.log10);
  const pad = Math.max(high - low, 0.1) * 0.05;
  return [low - pad, high + pad];
};

// The ticks of a logarithmic value axis that shows `shown` ([low, high] in
// decades, log10, as plotly reports the range of a log axis), as plotly axis
// attributes, for a graph `height` pixels high:
// - a labelled tick at every decade in view while they fit; where they do not,
//   every n-th decade (the multiples of n), the smallest n whose labels fit
//   (tickmode linear, tick0 0, dtick n: on a log axis plotly counts these in
//   decades);
// - over three decades or fewer, unlabelled grid lines at 2..9 between the
//   decades (minor ticks at those values);
// - where fewer than two decades are in view, plotly's own ticks (they label
//   values inside the decade: a zoom into part of a decade).
export const logTicks = (shown, height) => {
  if (!shown || !(shown[1] > shown[0])) return {};
  const [low, high] = shown;
  const first = Math.ceil(low);
  const last = Math.floor(high);
  const decades = last - first + 1;
  const axis = {};
  if (high - low <= 3) {
    const between = [];
    for (let e = Math.floor(low); e <= last; e += 1) {
      for (let k = 2; k <= 9; k += 1) between.push(Number(`${k}e${e}`));
    }
    axis.minor = { tickmode: "array", tickvals: between, ticks: "", showgrid: true };
  }
  if (decades >= 2) {
    const room = Math.max(1, Math.floor((height - notPlot) / tickPitch));
    // the decades labelled with a step n: the multiples of n from `first` to `last`
    const labelled = (n) => Math.floor(last / n) - Math.ceil(first / n) + 1;
    let step = 1;
    while (labelled(step) > room) step += 1;
    Object.assign(axis, { tickmode: "linear", tick0: 0, dtick: step });
  }
  return axis;
};
