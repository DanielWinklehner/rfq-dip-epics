import React from "react";
import Box from "@mui/material/Box";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import { useEpicsPV } from "React-Automation-Studio/components/SystemComponents/EpicsPV";
import { channelsOf, pvInfo, rolesOf, wordsOf } from "../../registry";
import { roleText } from "../../roles";
import PvAction from "../fields/PvAction";
import PvLamp from "../fields/PvLamp";
import PvText from "../fields/PvText";

// A sequence of the sequence service (docs/emulation/SEQUENCE.md): its state,
// the step that runs with what it waits for and its time against its limit,
// why it refused, stopped or was aborted, the start (asks first, listing what
// the sequence switches), the abort (asks nothing), the clear (only after an end: done,
// stopped, aborted; asks nothing, it switches nothing), the operator's "done"
// (only while the sequence waits for it, with the step's words large beside
// it), and every step with its state. Everything from the registry and the
// records: the words of the states are those of sequence.db, the steps' names
// and the list of what a start switches are records the service writes.

// The state words of the class (sequence.db) that change what is shown.
const waitingWord = "waiting for the operator";
const runningWord = "running";
const unusedWord = "not used";
// The ends a clear puts away (sequence.db: done, stopped, aborted).
const endWords = ["done", "stopped", "aborted"];

const indexOf = (pv, word) => pvInfo(pv).states?.indexOf(word) ?? -1;

const Line = ({ label, children }) => (
  <Stack direction="row" spacing={1} alignItems="baseline">
    <Typography variant="body2" color="text.secondary" sx={{ minWidth: 92, flex: "none" }}>
      {label}
    </Typography>
    <Box sx={{ minWidth: 0 }}>{children}</Box>
  </Stack>
);

const LongText = ({ pv }) => <PvText pv={pv} field="VAL$" />;

// One step slot: its number, its name and its state; a slot the sequence
// does not use is left out.
const Slot = ({ id, channel, n }) => {
  const roles = rolesOf(id, channel);
  const pv = useEpicsPV({ pv: roles.state });
  if (pv.initialized && Number(pv.value) === indexOf(roles.state, unusedWord)) return null;
  const running = pv.initialized && Number(pv.value) === indexOf(roles.state, runningWord);
  return (
    <Stack direction="row" spacing={1} alignItems="baseline" data-slot={channel} sx={{ fontWeight: running ? 700 : 400 }}>
      <Typography variant="body2" sx={{ width: 20, flex: "none", textAlign: "right", fontWeight: "inherit" }}>
        {n}
      </Typography>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <PvText pv={roles.name} />
      </Box>
      <Box sx={{ flex: "none" }}>
        <PvText pv={roles.state} />
      </Box>
    </Stack>
  );
};

// The operator's "done": shown only while the sequence waits for it.
const Prompt = ({ id }) => {
  const roles = rolesOf(id);
  const state = useEpicsPV({ pv: roles.state });
  if (!state.initialized || Number(state.value) !== indexOf(roles.state, waitingWord)) return null;
  return (
    <Stack direction="row" spacing={2} alignItems="center" data-sequence-prompt={id}
      sx={{ p: 1, border: 2, borderColor: "warning.main", borderRadius: 1 }}>
      <PvAction pv={roles.confirm_cmd} label="Done" variant="contained" />
      <Typography variant="h6" sx={{ lineHeight: 1.2 }}>
        <PvText pv={roles.step_name} />
      </Typography>
    </Stack>
  );
};

const Sequence = ({ id }) => {
  const roles = rolesOf(id);
  const state = useEpicsPV({ pv: roles.state });
  const ended = state.initialized && endWords.map((word) => indexOf(roles.state, word)).includes(Number(state.value));
  const slots = channelsOf(id);
  const confirm = pvInfo(roles.start_cmd).confirm;
  const switches = (
    <Box component="pre" sx={{ mt: 1, mb: 0, fontFamily: "inherit", whiteSpace: "pre-wrap" }} data-switches={id}>
      <LongText pv={roles.switches} />
    </Box>
  );
  return (
    <Stack spacing={1.5} data-sequence={id}>
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
        <PvAction pv={roles.start_cmd} label="Start" confirm={confirm} details={switches} />
        <PvAction pv={roles.abort_cmd} label="Abort" />
        <PvAction pv={roles.clear_cmd} label="Clear" disabled={!ended} />
        <Box sx={{ flex: 1 }} />
        <PvLamp pv={roles.service} label={roleText(id, "service")} words={wordsOf(id, undefined, "service")} />
      </Stack>
      <Prompt id={id} />
      <Line label="state">
        <PvText pv={roles.state} />
      </Line>
      <Line label="step">
        <PvText pv={roles.step} /> of <PvText pv={roles.steps} />: <PvText pv={roles.step_name} />
      </Line>
      <Line label="waits for">
        <LongText pv={roles.wait} />
      </Line>
      <Line label="time">
        <PvText pv={roles.elapsed} /> of <PvText pv={roles.limit} />
      </Line>
      <Line label="reason">
        <LongText pv={roles.reason} />
      </Line>
      <Stack spacing={0.25}>
        <Typography variant="subtitle2">Steps</Typography>
        {slots.map((channel, index) => (
          <Slot key={channel} id={id} channel={channel} n={index + 1} />
        ))}
      </Stack>
    </Stack>
  );
};

export default Sequence;
