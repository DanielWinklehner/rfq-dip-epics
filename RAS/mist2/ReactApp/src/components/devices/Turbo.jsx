import React from "react";
import RoleGrid from "./RoleGrid";

// Run request and run contact, the three status contacts and the state made
// from them, speed and current from the RS-232 record and that record's age.
// The NT 20's record (T38): the speed is INVALID while the pump stands; the load
// is shown beside it (the owner's decision of 2026-12-09); the current, which
// has no source, is in the expert view only, as are the record's 20 numbers and
// its version, under the unit's names (their meaning is not known).
// A pump of the TIC station (a channel of class turbo, T32) has the request,
// the state of the station as its read-back, the state's word, the speed and at speed
// where it has them, and what became of the last request (a refusal's word).
const rows = [
  ["run_cmd", "run_state"],
  ["accel", "atspeed"],
  ["failure", "state"],
  ["speed", "load"],
  ["age"],
  ["result"],
];

const Turbo = ({ id, channel }) => <RoleGrid id={id} channel={channel} rows={rows} />;

export default Turbo;
