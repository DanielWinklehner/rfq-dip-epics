import React from "react";
import Stack from "@mui/material/Stack";
import Channels from "./Channels";
import RoleGrid from "./RoleGrid";

// The board's state (the relay expansion the valves hang on, the channel list
// check), then one row per channel: the request beside the read-back of the
// relay; where a valve has position switches (T34), its position beside the
// comparison with the request, then the two switches.
const Valve = ({ id }) => (
  <Stack spacing={1.5}>
    <RoleGrid id={id} rows={[["expansion", "channels_check"]]} />
    <Channels
      id={id}
      rows={[
        ["cmd", "state"],
        ["position", "agree"],
        ["closed_end", "open_end"],
      ]}
    />
  </Stack>
);

export default Valve;
