import drawings from "../config/drawings.json";
import { alarmPvs, devices, drawnDevices, installedDevices } from "../registry";
import { tagHeight } from "./Tag";

export const overview = "Overview";
const defaultTagWidth = 210;

export const drawingOf = (page) => drawings.pages[page];

// The devices a page is about: on the Overview every device of a page, else
// the page's own (infrastructure is on the Infrastructure page only).
const devicesOf = (page) => (page === overview ? drawnDevices : installedDevices(page));

// Classes shown as a card of their own on their page, below the drawing, with
// the whole widget (a sequence: its buttons and steps do not fit in a tag).
const cardClasses = ["sequence"];

// The devices shown as a card below the drawing of their own page (a class of
// cardClasses): on the Overview as a tag, on their page only as the card.
export const cardsOf = (page) =>
  page === overview ? [] : installedDevices(page).filter((id) => cardClasses.includes(devices[id].class));

// Tags for the devices of a page that its drawing does not place, in the
// drawing's list area, column after column. A device added to the registry
// later appears here without any change to the drawing.
const listed = (page) => {
  const drawing = drawingOf(page);
  const placed = new Set(drawing.elements.map((element) => element.device));
  const { x, y, w = defaultTagWidth, h, gap = 12 } = drawing.list;
  let column = 0;
  let top = y;
  return devicesOf(page)
    .filter((id) => !placed.has(id) && !cardsOf(page).includes(id))
    .map((id) => {
      const height = tagHeight(id);
      if (top > y && top + height > y + h) {
        column += 1;
        top = y;
      }
      const tag = { device: id, tag: { x: x + column * (w + gap), y: top, w } };
      top += height + gap;
      return tag;
    });
};

// Every element of a page: placed by the drawing, or listed.
export const elementsOf = (page) => [
  ...drawingOf(page).elements.map((element) => ({
    ...element,
    tag: element.tag && { w: defaultTagWidth, ...element.tag },
  })),
  ...listed(page),
];

// The records whose worst state is the page's: those of everything it shows.
export const pageAlarmPvs = (page) => [
  ...new Set([
    ...elementsOf(page).flatMap((element) => alarmPvs(element.device, element.channel)),
    ...cardsOf(page).flatMap((id) => alarmPvs(id)),
  ]),
];
