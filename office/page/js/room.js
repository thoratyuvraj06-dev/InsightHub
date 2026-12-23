// What the office looks like: where every piece of art is on its sheet, and where it stands.
// All numbers are art pixels. The room is W wide and H high; the back wall ends at WALL.

export const W = 288, H = 304, WALL = 40;

// x, y, width, height on img/room.png
export const ART = {
  bin: [76, 61, 10, 13],
  bookshelf: [86, 61, 32, 10],
  cactus: [108, 0, 16, 29],
  carpet: [60, 61, 16, 16],
  clock: [118, 61, 12, 10],
  coffee: [130, 61, 8, 7],
  coffee_table: [124, 0, 28, 25],
  chair: [124, 40, 12, 16],
  desk: [0, 40, 44, 21],
  double_bookshelf: [76, 40, 32, 18],
  hanging_plant: [76, 0, 16, 30],
  large_plant: [0, 0, 32, 40],
  pc: [108, 40, 16, 17],
  plant: [61, 0, 15, 31],
  plant_2: [92, 0, 16, 29],
  counter: [44, 40, 32, 21],
  sofa: [0, 61, 32, 16],
  sofa_side: [48, 0, 13, 31],
  wall: [32, 0, 16, 32],
  whiteboard: [32, 61, 28, 16],
};

// One desk per agent. x is the middle of the desk, y its back edge.
export const DESKS = {
  main: { x: 144, y: 74 },
  verification: { x: 240, y: 74 },
  sports: { x: 48, y: 138 },
  political: { x: 144, y: 138 },
  financial: { x: 240, y: 138 },
  immigration: { x: 48, y: 202 },
  daily_news: { x: 144, y: 202 },
  additional: { x: 240, y: 202 },
};

// Things on the wall: name, left, top.
export const ON_WALL = [
  ['whiteboard', 130, 14], ['clock', 180, 16], ['double_bookshelf', 212, 15], ['bookshelf', 250, 17],
  ['hanging_plant', 0, 9], ['hanging_plant', 90, 9],
];

// Things on the floor: name, left, top, and whether to mirror it. The lowest edge decides who is in front.
const desks = Object.values(DESKS).flatMap(({ x, y }) => [['desk', x - 22, y], ['pc', x + 6, y - 9, false, y + 22], ['chair', x - 10, y - 17]]);
export const ON_FLOOR = [
  ...desks,
  ['counter', 32, 70], ['coffee', 38, 70, false, 92], ['coffee', 51, 72, false, 92], ['cactus', 68, 62], ['bin', 14, 80],
  ['sofa', 128, 238], ['sofa_side', 108, 252, false, 262], ['sofa_side', 167, 252, true, 262], ['coffee_table', 130, 262], ['coffee', 140, 264, false, 288],
  ['large_plant', 6, 254], ['plant', 262, 262], ['plant_2', 244, 270], ['cactus', 44, 270],
];

// Where feet cannot go: left, top, right, bottom.
export const BLOCKED = [
  ...Object.values(DESKS).map(({ x, y }) => [x - 25, y - 1, x + 25, y + 25]),
  [10, 66, 88, 95], [106, 238, 182, 292], [4, 280, 40, 300], [242, 284, 280, 300], [42, 288, 62, 302],
];

// Places people go, with the way they face once there.
// `via` is the free spot next to it: people walk there first, then take the last step.
const seat = ({ x, y }) => ({ x: x - 4, y: y + 2, dir: 'down', sit: true, via: [x, y - 6] });
export const PLACES = {
  ...Object.fromEntries(Object.entries(DESKS).map(([id, desk]) => [id, seat(desk)])),
  atChecker: [{ x: 208, y: 92, dir: 'right' }, { x: 272, y: 92, dir: 'left' }, { x: 208, y: 110, dir: 'right' }, { x: 272, y: 110, dir: 'left' }],
  atMain: [{ x: 176, y: 92, dir: 'left' }],
  coffee: [{ x: 40, y: 104, dir: 'up' }, { x: 56, y: 104, dir: 'up' }],
  lounge: [
    { x: 119, y: 275, dir: 'right', sit: true, via: [100, 276] }, { x: 169, y: 275, dir: 'left', sit: true, via: [188, 276] },
    { x: 136, y: 256, dir: 'down', sit: true, via: [136, 232] }, { x: 152, y: 256, dir: 'down', sit: true, via: [152, 232] },
    { x: 119, y: 287, dir: 'right', sit: true, via: [100, 288] }, { x: 169, y: 287, dir: 'left', sit: true, via: [188, 288] },
    { x: 84, y: 270, dir: 'right' }, { x: 206, y: 272, dir: 'left' },
  ],
};
