import React from "react";
import Link from "@mui/material/Link";
import Paper from "@mui/material/Paper";
import Stack from "@mui/material/Stack";
import { AlarmChip } from "../alarm/AlarmMarks";
import { useWorstAlarm } from "../alarm/AlarmStore";
import { widgetOf } from "../components/devices";
import Flags from "../components/Flags";
import TrendSet from "../components/TrendSet";
import { alarmPvs, devices } from "../registry";
import { trendPvs } from "../roles";
import { cardsOf, elementsOf } from "../synoptic/layout";
import Synoptic from "../synoptic/Synoptic";
import { openDeviceWindow } from "../windows";

// A device of a card class (a sequence) below the drawing: its name, which
// opens its window, its worst alarm and its whole widget.
const Card = ({ id }) => {
  const DeviceWidget = widgetOf(devices[id].class);
  return (
    <Paper variant="outlined" sx={{ p: 1.5, width: 560 }} data-card={id}>
      <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5 }}>
        <Link component="button" variant="subtitle1" onClick={() => openDeviceWindow(id)}>
          {devices[id].name}
        </Link>
        <AlarmChip state={useWorstAlarm(alarmPvs(id))} />
      </Stack>
      <DeviceWidget id={id} />
    </Paper>
  );
};

// A subsystem tab: the drawing of the subsystem (or the generated list of its
// devices), what the registry flags about them, and the trends of its own
// devices (copies from other pages, such as the MFC, are not trended twice).
const SubsystemPage = ({ page }) => {
  const elements = elementsOf(page);
  const flagged = [...new Set(elements.map((e) => e.device))].filter(
    (id) => Object.keys(devices[id].flags).length > 0
  );
  const trends = [
    ...new Set(
      elements
        .filter((e) => devices[e.device].page === page)
        .flatMap((e) => trendPvs(e.device, e.channel))
    ),
  ];
  return (
    <Stack spacing={1} sx={{ p: 1 }}>
      <Synoptic page={page} />
      {cardsOf(page).length > 0 && (
        <Stack direction="row" spacing={2} flexWrap="wrap" useFlexGap>
          {cardsOf(page).map((id) => (
            <Card key={id} id={id} />
          ))}
        </Stack>
      )}
      <Stack spacing={0.5}>
        {flagged.map((id) => (
          <Flags key={id} id={id} />
        ))}
      </Stack>
      <TrendSet pvs={trends} />
    </Stack>
  );
};

export default SubsystemPage;
