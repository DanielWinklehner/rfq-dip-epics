import React, { useState } from "react";
import Button from "@mui/material/Button";
import Dialog from "@mui/material/Dialog";
import DialogActions from "@mui/material/DialogActions";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import { useTheme } from "@mui/material/styles";
import Widget from "React-Automation-Studio/components/SystemComponents/Widgets/Widget";
import { alarmColors, alarmState } from "../../alarm/severity";

const PvActionComponent = (props) => {
  const theme = useTheme();
  const [asking, setAsking] = useState(false);
  const state = alarmState(props.initialized, props.alarmSeverity);
  const colors = alarmColors(theme, state);
  const send = () => props.handleImmediateChange(1);
  return (
    <>
      <Button
        variant={props.variant ?? "outlined"}
        color="inherit"
        size={props.size}
        disabled={props.disabled}
        onClick={() => (props.confirm ? setAsking(true) : send())}
        data-pv={props.pv}
        data-alarm={state}
        sx={{
          fontWeight: 700,
          whiteSpace: "nowrap",
          borderWidth: 2,
          borderColor: state === "ok" ? undefined : colors.stroke,
          borderStyle: colors.dashed ? "dashed" : "solid",
        }}
      >
        {props.label}
      </Button>
      {props.confirm && (
        <Dialog open={asking} onClose={() => setAsking(false)}>
          <DialogTitle>Confirm</DialogTitle>
          <DialogContent data-question={props.pv}>
            {props.confirm.text}
            {props.details}
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setAsking(false)}>Cancel</Button>
            <Button
              variant="contained"
              onClick={() => {
                send();
                setAsking(false);
              }}
            >
              {props.label}
            </Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  );
};

// A one-shot command (ALL HV OFF, a sequence's start, abort and done): a click
// writes 1, the record (or the service behind it) resets it. `confirm` = {
// text } from the registry asks first, with `details` below the question.
const PvAction = (props) => <Widget {...props} component={PvActionComponent} />;

export default PvAction;
