import React, { useEffect, useRef, useState, useSyncExternalStore } from "react";
import Plot from "react-plotly.js";
import Stack from "@mui/material/Stack";
import ToggleButton from "@mui/material/ToggleButton";
import ToggleButtonGroup from "@mui/material/ToggleButtonGroup";
import Typography from "@mui/material/Typography";
import { useTheme } from "@mui/material/styles";
import { useEpicsPV } from "React-Automation-Studio/components/SystemComponents/EpicsPV";
import { alarmState } from "../alarm/severity";
import { hasNonPositive, logRange, logTicks, notDrawnText, positiveRange, readScale, scaleKey, writeScale } from "./trendScale";

const keep = 3000; // points per line

// One line: every monitor update of the PV is appended to its series, which
// lives in a ref, so no state is set. A value is a point at the record's time
// stamp. An INVALID record and a lost connection end the line there (the
// value holds until then), and the next valid value starts it again.
const Series = ({ pv, series }) => {
  const { initialized, value, severity, timestamp } = useEpicsPV({ pv });
  useEffect(() => {
    const line = (series.current[pv] ??= { x: [], y: [] });
    const state = alarmState(initialized, severity);
    const valid = state !== "disconnected" && state !== "invalid";
    const last = line.x.length - 1;
    const drawing = last >= 0 && line.y[last] !== null;
    if (!valid && !drawing) return;
    // Never before the point before. A line starts when its value arrives:
    // the time stamp of a record that is not processed can be days old.
    const stamp = state === "disconnected" ? Date.now() : Number(timestamp) * 1000;
    const time = new Date(Math.max(stamp, drawing ? line.x[last].getTime() : Date.now()));
    if (valid) {
      line.x.push(time);
      line.y.push(Number(value));
    } else {
      line.x.push(time, time);
      line.y.push(line.y[last], null);
    }
    while (line.x.length > keep) {
      line.x.shift();
      line.y.shift();
    }
  }, [initialized, value, severity, timestamp, pv, series]);
  return null;
};

// The value axis of a kind of graph (role and unit), the same in every graph of
// that kind: in this window, in the other windows of the browser (the storage
// event), and after a reload (localStorage). Where the storage is not there or
// throws, the choice lasts as long as the page.
const chosen = new Map(); // key -> scale, for this page
const listeners = new Set();
const storage = () => {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
};
const tell = () => listeners.forEach((listener) => listener());
const subscribe = (listener) => {
  listeners.add(listener);
  if (listeners.size === 1) window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) window.removeEventListener("storage", onStorage);
  };
};
const onStorage = () => {
  chosen.clear();
  tell();
};
const scaleOf = (key, units) => {
  if (!chosen.has(key)) chosen.set(key, readScale(storage(), key, units));
  return chosen.get(key);
};
const choose = (key, scale) => {
  chosen.set(key, scale);
  writeScale(storage(), key, scale);
  tell();
};
const useScale = (key, units) => {
  const scale = useSyncExternalStore(subscribe, () => scaleOf(key, units));
  return [scale, (next) => choose(key, next)];
};

// The title line of a graph, with the switch of its value axis.
const ScaleSwitch = ({ title, scale, onChange }) => (
  <ToggleButtonGroup
    exclusive
    size="small"
    value={scale}
    onChange={(event, next) => next !== null && onChange(next)}
    aria-label={`value axis of ${title}`}
    data-scale-switch={scale}
    sx={{ height: 20, "& .MuiToggleButton-root": { py: 0, px: 0.75, fontSize: 11, lineHeight: 1.2, textTransform: "none" } }}
  >
    <ToggleButton value="linear" aria-label="linear value axis">
      lin
    </ToggleButton>
    <ToggleButton value="log" aria-label="logarithmic value axis">
      log
    </ToggleButton>
  </ToggleButtonGroup>
);

// A time-stamped trend of some PVs on monitors, redrawn every `redraw` ms
// (once a second unless told otherwise) while it is visible. It replaces RAS GraphY, whose display loop sets state in an
// effect every 100 ms (GraphY.tsx, PlotData: setTimeout -> setTrigger ->
// effect -> setDelayedData): with a dozen graphs mounted, React's count of
// nested effect updates never returns to zero and reaches its limit. Here the
// redraw is set from a timer, outside the effect phase. The history grows
// while the page is hidden, as with the mounted pages of the 2023 GUI.
//
// A monitor sends a value when it changes, and the value holds until the next
// one: the lines are steps, and each runs on to the present (the browser's
// clock; the points carry the IOC's). A zoom by the operator stays until a
// double click; a zoom of the value axis is dropped when its scale changes
// (a linear range means nothing on a log axis), the time axis keeps its zoom.
// The ticks of a log axis follow the range it shows (a zoom, a line hidden in
// the legend, a double click back): plotly's range after each draw
// (plotly_afterplot); a change redraws the graph at once. On the first draw,
// and after a switch to log, the range of the lines as plotly's autorange
// would show it.
//
// `title` heads the graph; `kind` (role) and `units` name the kind of graph
// whose value axis is linear or logarithmic: by the unit at first (log for a
// unit that spans decades, fields/format.js), then as the operator switches it.
const Trend = ({ pvs, legend, title, kind, units, height, redraw = 1000 }) => {
  const theme = useTheme();
  const [scale, setScale] = useScale(scaleKey(kind, units), units);
  const log = scale === "log";
  const series = useRef({});
  const box = useRef(null);
  const opened = useRef(Date.now());
  const [drawn, setDrawn] = useState(opened.current);
  const plot = useRef(null); // plotly's graph div
  const shown = useRef(null); // { type, range } of the value axis as last drawn
  const afterPlot = () => {
    const y = plot.current?._fullLayout?.yaxis;
    if (!y?.range) return;
    const [low, high] = y.range.map(Number);
    const last = shown.current;
    if (last && last.type === y.type && Math.abs(last.range[0] - low) < 1e-3 && Math.abs(last.range[1] - high) < 1e-3) return;
    shown.current = { type: y.type, range: [low, high] };
    if (y.type === "log") setTimeout(() => setDrawn(Date.now()), 0);
  };
  useEffect(() => {
    const timer = setInterval(() => {
      if (box.current?.offsetParent) setDrawn(Date.now());
    }, redraw);
    return () => clearInterval(timer);
  }, [redraw]);
  const lines = pvs.map((pv, index) => {
    const { x = [], y = [] } = series.current[pv] ?? {};
    const last = x.length - 1;
    const holds = last >= 0 && y[last] !== null && drawn > x[last].getTime();
    return {
      x: holds ? [...x, new Date(drawn)] : x,
      y: holds ? [...y, y[last]] : y,
      name: legend[index],
      type: "scatter",
      mode: "lines",
      line: { shape: "hv" },
    };
  });
  // Without a value Plotly draws axes of its own invention. Leave them out, and say what an
  // empty graph means once the values have had time to arrive.
  const empty = lines.every((line) => !line.x.length);
  const told = empty && drawn - opened.current > 3000;
  // On a log axis: values of zero or below are not drawn, and the graph says so; with no
  // positive value at all the axis has nothing to show its labels for.
  const ys = lines.map((line) => line.y);
  const hidden = log && hasNonPositive(ys);
  const nothing = log && !positiveRange(ys);
  const range = shown.current?.type === "log" ? shown.current.range : logRange(ys);
  const ticks = log ? logTicks(range, height) : {};
  if (ticks.minor) Object.assign(ticks.minor, { gridcolor: theme.palette.divider, griddash: "dot" });
  const axis = {
    gridcolor: theme.palette.divider,
    linecolor: theme.palette.text.secondary,
    zeroline: false,
    automargin: true,
    showticklabels: !empty,
  };
  return (
    <>
      <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={1}>
        <Typography variant="subtitle2">{title}</Typography>
        <ScaleSwitch title={title} scale={scale} onChange={setScale} />
      </Stack>
      <div ref={box} style={{ width: "100%", height }}>
        {pvs.map((pv) => (
          <Series key={pv} pv={pv} series={series} />
        ))}
        <Plot
          data={lines}
          layout={{
            datarevision: drawn,
            uirevision: true,
            autosize: true,
            margin: { t: 8, r: 8, b: 32, l: 8 },
            paper_bgcolor: "rgba(0,0,0,0)",
            plot_bgcolor: "rgba(0,0,0,0)",
            font: { color: theme.palette.text.secondary, size: 11 },
            xaxis: { ...axis, type: "date" },
            yaxis: {
              ...axis,
              showticklabels: !empty && !nothing,
              type: scale,
              uirevision: scale,
              ...(log && { tickformat: ".1e", ...ticks }),
            },
            annotations: [
              ...(told ? [{ text: "no valid value yet", showarrow: false, xref: "paper", yref: "paper", x: 0.5, y: 0.5 }] : []),
              ...(hidden
                ? [
                    {
                      text: notDrawnText,
                      showarrow: false,
                      xref: "paper",
                      yref: "paper",
                      x: 0,
                      xanchor: "left",
                      y: 1,
                      yanchor: "top",
                      bgcolor: theme.palette.background.paper,
                      font: { color: theme.palette.warning.main },
                    },
                  ]
                : []),
            ],
            showlegend: true,
            legend: { orientation: "h", x: 1, xanchor: "right", y: 1, yanchor: "bottom", bgcolor: "rgba(0,0,0,0)" },
          }}
          config={{ displaylogo: false }}
          onInitialized={(figure, graph) => {
            plot.current = graph;
          }}
          onUpdate={(figure, graph) => {
            plot.current = graph;
          }}
          onAfterPlot={afterPlot}
          useResizeHandler
          style={{ width: "100%", height: "100%" }}
        />
      </div>
    </>
  );
};

export default Trend;
