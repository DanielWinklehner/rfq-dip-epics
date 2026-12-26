import { useEpicsPV } from "React-Automation-Studio/components/SystemComponents/EpicsPV";
import { useContextMenu } from "React-Automation-Studio/components/SystemComponents/Utils/widgetHooks";
import { alarmState, displayText, quietState } from "../../alarm/severity";
import { isText, pvInfo } from "../../registry";
import { valueText } from "./format";

// A read-back for display: the RAS socket hook sets the PV's state in the
// socket handler, and nothing here sets state in an effect. (The RAS Widget
// and PV components pass every update on through three effects that each set
// state; with a few hundred of them mounted, React's count of nested
// passive-effect updates never returns to zero and reaches its limit.)
// `words` are the registry's words for the values; `field` reads another
// field of the record (VAL$ for the full text of a long string). A record the
// registry marks invalid_at_rest is "quiet" while INVALID, and `why` gives the
// registry's reason (a tooltip where the field is).
const useReading = (name, words, field) => {
  const text = !words && isText(name);
  const pv = useEpicsPV({ pv: field ? `${name}.${field}` : name, useStringValue: text });
  const why = pvInfo(name)?.invalid_at_rest;
  const state = quietState(alarmState(pv.initialized, pv.severity), why);
  const [menu, openMenu] = useContextMenu([{ PVs: [pv] }], true);
  return {
    state,
    text: displayText(state, valueText(pv, words, text)),
    on: Number(pv.value) !== 0,
    why: state === "quiet" ? why : undefined,
    menu,
    openMenu,
  };
};

export default useReading;
