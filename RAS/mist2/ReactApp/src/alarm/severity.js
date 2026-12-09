import { alpha } from "@mui/material/styles";

// The one place that decides how an alarm state looks (LAYOUT.md 1.2). Every
// field, lamp, tag, symbol, tab and chip of the GUI takes its colours, marker
// and word from here. The state comes from the record's severity alone.

const severityStates = ["ok", "minor", "major", "invalid"];
const rank = { ok: 0, quiet: 0, minor: 1, major: 2, invalid: 3, disconnected: 4 };

// "disconnected" while Channel Access has no connection, else the severity.
export const alarmState = (initialized, severity) =>
  initialized ? (severityStates[Number(severity)] ?? "invalid") : "disconnected";

// "quiet": a record the registry marks invalid_at_rest while it is INVALID: no
// alarm, a neutral "no value" in place of the value (T38). Any other state of
// it (valid, MINOR, MAJOR, no connection) is shown as for every record.
export const quietState = (state, invalidAtRest) => (invalidAtRest && state === "invalid" ? "quiet" : state);

export const worst = (states) =>
  states.reduce((a, b) => (rank[b] > rank[a] ? b : a), "ok");

// Marker after the value and the word that replaces it. The marker carries the
// state for grayscale printouts and colour-blind readers.
const markers = { ok: "", quiet: "", minor: "▲", major: "■", invalid: "?", disconnected: "×" };
const words = { invalid: "INVALID", disconnected: "no connection", quiet: "no value" };
export const stateNames = {
  ok: "NO_ALARM",
  quiet: "no value",
  minor: "MINOR",
  major: "MAJOR",
  invalid: "INVALID",
  disconnected: "no connection",
};

// The alarm status names of EPICS base (menuAlarmStat). Channel Access sends
// only the first 16 as strings, so the others arrive as numbers.
const statusNames = [
  "NO_ALARM", "READ", "WRITE", "HIHI", "HIGH", "LOLO", "LOW", "STATE", "COS", "COMM", "TIMEOUT",
  "HWLIMIT", "CALC", "SCAN", "LINK", "SOFT", "BAD_SUB", "UDF", "DISABLE", "SIMM", "READ_ACCESS",
  "WRITE_ACCESS",
];
export const statusName = (value) => (/^\d+$/.test(String(value)) ? statusNames[Number(value)] : value);

export const marker = (state) => markers[state];
export const alarmWord = (state) => words[state];

// The text a value field shows: the value text with the marker, or the word
// that replaces it when the value cannot be trusted.
export const displayText = (state, text) => words[state] ?? [text, markers[state]].filter(Boolean).join(" ");

// Colours of a state: fill, stroke (border or outline), text, dashed outline.
export const alarmColors = (theme, state) => {
  if (state === "ok" || state === "quiet") {
    return {
      fill: "transparent",
      stroke: theme.palette.divider,
      text: state === "quiet" ? theme.palette.text.secondary : theme.palette.text.primary,
      dashed: false,
    };
  }
  const main = theme.palette.alarm[state].main;
  return {
    fill: alpha(main, 0.3),
    stroke: main,
    text: theme.palette.mode === "dark" ? theme.palette.common.white : theme.palette.common.black,
    dashed: state === "disconnected",
  };
};

// sx for a MUI outlined TextField in a state.
export const fieldSx = (theme, state) => {
  const colors = alarmColors(theme, state);
  const plain = state === "ok" || state === "quiet";
  return {
    width: "100%",
    "& .MuiOutlinedInput-root": { background: colors.fill },
    "& .MuiOutlinedInput-notchedOutline": {
      borderColor: plain ? undefined : colors.stroke,
      borderStyle: colors.dashed ? "dashed" : "solid",
      borderWidth: plain ? undefined : 2,
    },
    "& .MuiInputBase-input": {
      fontWeight: plain ? undefined : 600,
      fontStyle: state === "disconnected" || state === "quiet" ? "italic" : undefined,
      color: state === "quiet" ? colors.text : undefined,
    },
  };
};
