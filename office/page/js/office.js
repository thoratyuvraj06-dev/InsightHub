// Draws the office and moves the people in it. It knows nothing about news:
// the app tells it who is where and doing what, with office.set(id, {...}).

import { ART, BLOCKED, DESKS, H, ON_FLOOR, ON_WALL, PLACES, W, WALL } from './room.js';

const CELL = 8; // size of the squares that paths are found on
const COLS = W / CELL, ROWS = H / CELL;
const FRAMES = { walk: [0, 1, 2, 1], stand: [1], sit: [7], type: [3, 4], read: [5, 6] };
const PACE = { walk: 7, type: 5, read: 0.8 }; // pictures per second
const DIR_ROW = { down: 0, up: 1, right: 2, left: 2 };
const CEILING = '#1b3340', WOOD_SHADE = 'rgba(40,20,10,.22)';

// Little signs above a head, drawn dot by dot.
const SIGNS = {
  search: ['.###...', '#...#..', '#...#..', '#...#..', '.###...', '....##.', '.....##'],
  write: ['.......', '.......', '#..#..#', '#..#..#', '.......', '.......'],
  paper: ['#####..', '#...##.', '#.##.#.', '#....#.', '#.##.#.', '#....#.', '######.'],
  check: ['......#', '.....##', '#...##.', '##.##..', '.###...', '..#....'],
  alert: ['..##...', '..##...', '..##...', '..##...', '.......', '..##...'],
  wait: ['#######', '.#...#.', '..#.#..', '...#...', '..#.#..', '.#.#.#.', '#######'],
};
const DIGITS = ['###,#.#,#.#,#.#,###', '.#.,##.,.#.,.#.,###', '###,..#,###,#..,###', '###,..#,.##,..#,###', '#.#,#.#,###,..#,..#', '###,#..,###,..#,###', '###,#..,###,#.#,###', '###,..#,.#.,.#.,.#.', '###,#.#,###,#.#,###', '###,#.#,###,..#,###'];

const load = (src) => new Promise((done, fail) => {
  const image = new Image();
  image.onload = () => done(image);
  image.onerror = () => fail(new Error(`${src} did not load`));
  image.src = src;
});

const free = new Uint8Array(COLS * ROWS);
for (let r = 0; r < ROWS; r++) for (let c = 0; c < COLS; c++) {
  const x = c * CELL + 4, y = r * CELL + 4;
  free[r * COLS + c] = y > WALL + 8 && !BLOCKED.some(([l, t, right, b]) => x > l && x < right && y > t && y < b) ? 1 : 0;
}

const nearestFree = (x, y) => {
  let best = 0, gap = Infinity;
  for (let i = 0; i < free.length; i++) {
    if (!free[i]) continue;
    const d = Math.hypot((i % COLS) * CELL + 4 - x, Math.floor(i / COLS) * CELL + 4 - y);
    if (d < gap) { gap = d; best = i; }
  }
  return best;
};

/** The shortest way from one free spot to another, as a list of corners. */
export function findPath(from, to) {
  const start = nearestFree(...from), goal = nearestFree(...to);
  const cameFrom = new Int32Array(free.length).fill(-1);
  cameFrom[start] = start;
  const queue = [start];
  for (let n = 0; n < queue.length && cameFrom[goal] < 0; n++) {
    const i = queue[n], c = i % COLS;
    for (const j of [c > 0 ? i - 1 : -1, c < COLS - 1 ? i + 1 : -1, i - COLS, i + COLS]) {
      if (j >= 0 && j < free.length && free[j] && cameFrom[j] < 0) { cameFrom[j] = i; queue.push(j); }
    }
  }
  if (cameFrom[goal] < 0) return [to];
  const cells = [];
  for (let i = goal; i !== start; i = cameFrom[i]) cells.unshift(i);
  const corners = cells.filter((i, n) => n === cells.length - 1 || cells[n + 1] - i !== i - (n ? cells[n - 1] : start));
  return [...corners.map((i) => [(i % COLS) * CELL + 4, Math.floor(i / COLS) * CELL + 4]), to];
}

export class Office {
  /** people: [{ id, row }] where row is the person's place on img/cast.png */
  constructor(canvas, people, { onMove } = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.onMove = onMove;
    this.still = matchMedia('(prefers-reduced-motion: reduce)');
    this.notes = []; // colours of the notes on the whiteboard
    this.night = false;
    this.busy = false; // while true, nobody strolls around
    this.people = people.map(({ id, row }) => {
      const home = PLACES[id];
      return { id, row, x: home.x, y: home.y, dir: 'down', act: 'sit', seat: home, path: [], sign: null, count: 0, queue: [], pause: 0, time: Math.random() * 9 };
    });
    this.cat = { x: 206, y: 250, dir: 'right', path: [], pause: 3, sit: true, time: 0 };
    this.stroll = 4;
  }

  async start() {
    [this.room, this.cast, this.pet] = await Promise.all([load('img/room.png'), load('img/cast.png'), load('img/cat.png')]);
    this.resize();
    let last = performance.now(), wait = 0;
    const tick = (now) => {
      requestAnimationFrame(tick);
      wait += now - last; last = now;
      if (wait < 38 || !this.canvas.offsetParent) return; // about 25 pictures a second is plenty for pixel art
      this.step(Math.min(wait, 200) / 1000); wait = 0;
      this.draw();
    };
    requestAnimationFrame(tick);
  }

  /** Whole screen pixels per art pixel keep the art crisp. Extra width shows more floor. */
  resize() {
    const box = this.canvas.parentElement, dpr = devicePixelRatio || 1;
    const room = box.clientWidth * dpr, tall = (parseFloat(getComputedStyle(box).getPropertyValue('--tallest')) || 460) * dpr;
    const most = Math.min(room / W, tall / H);
    this.zoom = most >= 2 ? Math.floor(most) : Math.max(1, Math.floor(most * 2) / 2); // half steps only where whole ones are too coarse
    this.canvas.width = Math.round(room); this.canvas.height = H * this.zoom;
    this.canvas.style.height = `${(H * this.zoom) / dpr}px`;
    this.left = Math.floor((this.canvas.width / this.zoom - W) / 2); // art pixels of extra floor on the left
    this.scale = this.zoom / dpr; // CSS pixels per art pixel
    box.style.setProperty('--px', this.scale); box.style.setProperty('--left', this.left);
    this.paintBackground();
    if (this.cast) this.draw();
  }

  person(id) { return this.people.find((p) => p.id === id); }

  /** Tell someone what to do. Anything left on their list is dropped.
   *  steps: [{ go: 'lounge', act: 'read', sign: 'search', count: 3, hold: 1.2 }, ...]
   *  `drop` takes the sign down on arrival. */
  set(id, ...steps) {
    const p = this.person(id);
    p.queue = steps; p.pause = 0;
    if (!p.path.length || steps[0]?.go) this.next(p);
  }

  next(p) {
    const step = p.queue.shift();
    if (!step) return;
    p.sign = step.sign ?? null; p.count = step.count ?? 0;
    p.after = step;
    const spots = [step.go ? PLACES[step.go] : p.seat].flat();
    const taken = this.people.filter((o) => o !== p).map((o) => o.seat);
    const target = spots.includes(p.seat) ? p.seat : spots.find((s) => !taken.includes(s)) ?? spots[0];
    if (target === p.seat && !p.path.length) return this.arrive(p);
    const from = p.seat?.via && !p.path.length ? p.seat.via : [p.x, p.y];
    const way = findPath(from, target.via ?? [target.x, target.y]);
    p.path = this.still.matches ? [] : [...(p.seat?.via && !p.path.length ? [from] : []), ...way, [target.x, target.y]];
    p.seat = target;
    if (!p.path.length) { p.x = target.x; p.y = target.y; this.arrive(p); }
  }

  arrive(p) {
    const step = p.after ?? {};
    p.dir = p.seat.dir;
    p.act = step.act ?? (p.seat.sit ? 'sit' : 'stand');
    if (!p.seat.sit && p.act === 'sit') p.act = 'stand';
    p.pause = step.hold ?? 0;
    if (step.drop) p.sign = null;
    p.after = null;
    if (p.queue.length && !p.pause) this.next(p);
  }

  walk(who, speed, dt) {
    let left = speed * dt;
    while (left > 0 && who.path.length) {
      const [tx, ty] = who.path[0], dx = tx - who.x, dy = ty - who.y, far = Math.hypot(dx, dy);
      if (far > 0.5) who.dir = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 'right' : 'left') : dy > 0 ? 'down' : 'up';
      if (far <= left) { who.x = tx; who.y = ty; who.path.shift(); left -= far; }
      else { who.x += (dx / far) * left; who.y += (dy / far) * left; left = 0; }
    }
  }

  step(dt) {
    for (const p of this.people) {
      p.time += dt;
      if (p.path.length) {
        p.act = 'walk'; this.walk(p, this.busy ? 74 : 40, dt);
        if (!p.path.length) this.arrive(p);
      } else if (p.pause > 0 && (p.pause -= dt) <= 0 && p.queue.length) this.next(p);
    }
    if (this.still.matches) return;
    const cat = this.cat;
    cat.time += dt;
    if (cat.path.length) { this.walk(cat, 26, dt); if (!cat.path.length) { cat.sit = true; cat.dir = 'down'; cat.pause = 5 + Math.random() * 14; } }
    else if ((cat.pause -= dt) <= 0) {
      const spots = [[206, 250], [92, 120], [196, 186], [92, 186], [20, 236], [196, 122], [224, 290]];
      cat.sit = false; cat.path = findPath([cat.x, cat.y], spots[Math.floor(Math.random() * spots.length)]);
    }
    if (!this.busy && (this.stroll -= dt) <= 0) { // someone gets a coffee now and then
      this.stroll = 5 + Math.random() * 8;
      const idle = this.people.filter((p) => !p.path.length && !p.queue.length && p.seat === PLACES[p.id]);
      const p = idle[Math.floor(Math.random() * idle.length)];
      if (p && idle.length > 5) this.set(p.id, { go: Math.random() < 0.5 ? 'coffee' : 'lounge', hold: 6 + Math.random() * 8 }, { go: p.id });
    }
  }

  // ------------------------------------------------------------ drawing

  piece(ctx, name, x, y, flip) {
    const [sx, sy, w, h] = ART[name];
    if (!flip) return ctx.drawImage(this.room, sx, sy, w, h, x, y, w, h);
    ctx.save(); ctx.translate(x + w, y); ctx.scale(-1, 1); ctx.drawImage(this.room, sx, sy, w, h, 0, 0, w, h); ctx.restore();
  }

  /** Everything that never moves, painted once. */
  paintBackground() {
    if (!this.room) return;
    const wide = Math.ceil(this.canvas.width / this.zoom) + 1, back = this.back = document.createElement('canvas');
    back.width = wide; back.height = H;
    const ctx = back.getContext('2d'), start = (this.left % 16) - 16;
    for (let x = start; x < wide; x += 16) {
      for (let y = 232; y < H; y += 16) this.piece(ctx, 'carpet', x, y);
      this.piece(ctx, 'wall', x, WALL - 32);
    }
    for (let y = WALL, n = 0; y < 232; y += 8, n++) { // floorboards: long planks in three shades of wood
      for (let x = ((this.left + n * 29) % 72) - 72, k = n; x < wide; x += 72, k++) {
        ctx.fillStyle = ['#bd8656', '#b67f50', '#c28b5b'][(k * 7 + n * 5) % 3]; ctx.fillRect(x, y, 72, 8);
        ctx.fillStyle = '#a5714a'; ctx.fillRect(x, y + 7, 72, 1); ctx.fillRect(x + 71, y, 1, 7);
      }
    }
    ctx.fillStyle = CEILING; ctx.fillRect(0, 0, wide, 8);
    ctx.fillStyle = WOOD_SHADE; ctx.fillRect(0, WALL, wide, 3); ctx.fillRect(0, 230, wide, 2);
    ctx.fillStyle = 'rgba(255,255,255,.2)'; ctx.fillRect(0, 235, wide, 1);
    ctx.translate(this.left, 0);
    this.rug(ctx, 106, 58, 76, 60, '#a32a52', '#d9688c'); this.rug(ctx, 202, 58, 76, 60, '#2c6b57', '#7fbf9f');
    ctx.fillStyle = WOOD_SHADE;
    for (const { x, y } of Object.values(DESKS)) ctx.fillRect(x - 21, y + 17, 42, 6);
    for (const [name, x, y] of ON_WALL) this.piece(ctx, name, x, y);
    this.window(ctx, 30, 12); if (this.left > 60) { this.window(ctx, -54, 12); this.window(ctx, 300, 12); }
    for (let x = -96; x > -this.left - 30; x -= 96) this.piece(ctx, 'plant', x + 60, 60);
    for (let x = W + 20; x < W + this.left; x += 96) this.piece(ctx, 'plant_2', x, 60);
  }

  rug(ctx, x, y, w, h, colour, line) {
    ctx.fillStyle = colour; ctx.fillRect(x + 1, y, w - 2, h); ctx.fillRect(x, y + 1, w, h - 2);
    ctx.strokeStyle = line; ctx.strokeRect(x + 3.5, y + 3.5, w - 7, h - 7);
  }

  /** A window that shows the time of day outside. */
  window(ctx, x, y) {
    const hour = new Date().getHours();
    const [sky, low] = hour < 6 || hour >= 20 ? ['#131c3a', '#22305c'] : hour < 8 ? ['#8fb6d9', '#f3b38a'] : hour >= 17 ? ['#5b6aa8', '#ef8f6b'] : ['#8ecbef', '#cfeafa'];
    ctx.fillStyle = '#3a2417'; ctx.fillRect(x, y, 42, 20);
    ctx.fillStyle = sky; ctx.fillRect(x + 2, y + 2, 38, 10);
    ctx.fillStyle = low; ctx.fillRect(x + 2, y + 12, 38, 6);
    ctx.fillStyle = hour < 6 || hour >= 20 ? '#0c1226' : '#4f6b86';
    [[4, 5], [10, 8], [15, 4], [24, 9], [30, 6], [35, 3]].forEach(([dx, tall]) => ctx.fillRect(x + dx, y + 18 - tall, 4, tall));
    if (hour < 6 || hour >= 17) { ctx.fillStyle = '#ffd97a'; [[11, 12], [13, 14], [25, 11], [27, 14], [31, 14]].forEach(([dx, dy]) => ctx.fillRect(x + dx, y + dy, 1, 1)); }
    ctx.fillStyle = '#7a4a2a'; ctx.fillRect(x, y, 42, 2); ctx.fillRect(x, y + 18, 42, 2); ctx.fillRect(x, y, 2, 20); ctx.fillRect(x + 40, y, 2, 20); ctx.fillRect(x + 20, y, 2, 20);
  }

  draw() {
    const { ctx, zoom } = this;
    if (!this.back) return;
    ctx.imageSmoothingEnabled = false;
    ctx.setTransform(zoom, 0, 0, zoom, 0, 0);
    ctx.drawImage(this.back, 0, 0);
    ctx.setTransform(zoom, 0, 0, zoom, this.left * zoom, 0);
    if (this.notes.length) { ctx.fillStyle = '#f1ecea'; ctx.fillRect(133, 17, 23, 10); }
    this.notes.slice(0, 24).forEach((colour, n) => { ctx.fillStyle = colour; ctx.fillRect(133 + (n % 8) * 3, 17 + Math.floor(n / 8) * 3, 2, 2); });
    const things = ON_FLOOR.map(([name, x, y, flip, front]) => ({ front: front ?? y + ART[name][3], paint: () => this.piece(ctx, name, x, y, flip) }));
    for (const p of this.people) things.push({ front: p.act === 'walk' || !p.seat.sit ? p.y : p.y + 0.5, paint: () => this.paintPerson(p) });
    things.push({ front: this.cat.y, paint: () => this.paintCat() });
    things.sort((a, b) => a.front - b.front).forEach((t) => t.paint());
    if (this.night) this.paintNight();
    for (const p of this.people) if (p.sign) this.paintSign(p);
    this.onMove?.(this.people);
  }

  paintPerson(p) {
    const frames = FRAMES[p.act], frame = this.still.matches ? frames[0] : frames[Math.floor(p.time * (PACE[p.act] ?? 1)) % frames.length];
    const x = Math.round(p.x) - 8, y = Math.round(p.y) - 32, sx = frame * 16, sy = p.row * 96 + DIR_ROW[p.dir] * 32, { ctx } = this;
    if (p.act === 'walk' || p.act === 'stand') { ctx.fillStyle = 'rgba(30,15,8,.25)'; ctx.fillRect(x + 3, y + 30, 10, 2); }
    if (p.dir !== 'left') return ctx.drawImage(this.cast, sx, sy, 16, 32, x, y, 16, 32);
    ctx.save(); ctx.translate(x + 16, y); ctx.scale(-1, 1); ctx.drawImage(this.cast, sx, sy, 16, 32, 0, 0, 16, 32); ctx.restore();
  }

  paintCat() {
    const { ctx, cat } = this, x = Math.round(cat.x), y = Math.round(cat.y), step = Math.floor(cat.time * 7) % 3;
    if (cat.sit) return ctx.drawImage(this.pet, 48, 0, 16, 32, x - 8, y - 30, 16, 32);
    if (cat.dir === 'up' || cat.dir === 'down') return ctx.drawImage(this.pet, step * 16, cat.dir === 'up' ? 32 : 0, 16, 32, x - 8, y - 30, 16, 32);
    if (cat.dir === 'right') return ctx.drawImage(this.pet, step * 32, 64, 32, 32, x - 16, y - 30, 32, 32);
    ctx.save(); ctx.translate(x + 16, y - 30); ctx.scale(-1, 1); ctx.drawImage(this.pet, step * 32, 64, 32, 32, 0, 0, 32, 32); ctx.restore();
  }

  paintNight() {
    const { ctx } = this;
    ctx.globalCompositeOperation = 'multiply'; ctx.fillStyle = '#7480b4'; ctx.fillRect(-this.left, 8, this.canvas.width / this.zoom, H);
    ctx.globalCompositeOperation = 'lighter';
    for (const p of this.people) { // a lit screen for whoever is working
      if (p.act !== 'type' && p.act !== 'read') continue;
      const glow = ctx.createRadialGradient(p.x + 8, p.y - 10, 2, p.x + 8, p.y - 10, 30);
      glow.addColorStop(0, 'rgba(255,214,140,.5)'); glow.addColorStop(1, 'rgba(255,214,140,0)');
      ctx.fillStyle = glow; ctx.fillRect(p.x - 24, p.y - 42, 64, 64);
    }
    ctx.globalCompositeOperation = 'source-over';
  }

  /** The sign above a head: a white box with a small drawing, and a number when there is one. */
  paintSign(p) {
    const { ctx } = this, dots = SIGNS[p.sign], digits = p.count ? String(p.count).split('') : [];
    const w = 13 + digits.length * 4, bob = this.still.matches ? 0 : Math.round(Math.sin(p.time * 3) * 0.7);
    const x = Math.round(p.x - w / 2), y = Math.round(p.y) - (p.act === 'walk' || p.act === 'stand' ? 46 : 41) + bob;
    ctx.fillStyle = '#1b2430'; ctx.fillRect(x + 1, y - 1, w - 2, 13); ctx.fillRect(x, y, w, 11);
    ctx.fillRect(x + w / 2 - 2, y + 12, 4, 1); ctx.fillRect(x + w / 2 - 1, y + 13, 2, 1);
    ctx.fillStyle = '#fff'; ctx.fillRect(x + 1, y, w - 2, 11); ctx.fillRect(x + w / 2 - 1, y + 11, 2, 2);
    ctx.fillStyle = { alert: '#c2255c', check: '#0f7a55' }[p.sign] ?? '#1b2430';
    const lit = p.sign === 'write' && !this.still.matches ? Math.floor(p.time * 3) % 4 : 9;
    dots.forEach((line, r) => [...line].forEach((dot, c) => { if (dot === '#' && c / 3 <= lit) ctx.fillRect(x + 3 + c, y + 2 + r, 1, 1); }));
    digits.forEach((d, n) => DIGITS[d].split(',').forEach((line, r) => [...line].forEach((dot, c) => { if (dot === '#') ctx.fillRect(x + 11 + n * 4 + c, y + 3 + r, 1, 1); })));
  }
}
