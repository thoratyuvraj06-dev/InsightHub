// The screen: opens the office, starts runs, follows them, and shows reports.

import { AGENTS, SPECIALISTS, SUGGESTIONS } from './agents.js';
import { $, el, face, money, plural, remember, smooth } from './dom.js';
import { Office } from './office.js';
import { Progress } from './progress.js';
import { drawReport, goToStory } from './report.js';
import { DESKS } from './room.js';
import { get, send } from './server.js';
import { drawSettings } from './settings.js';

const LOOK_AGAIN = { busy: 1200, idle: 20000, lost: 4000 }; // milliseconds until the server is asked again
const DEMO = document.documentElement.hasAttribute('data-demo'); // a copy without a server (office/make_demo.py): it only plays the example

let info = null; // what /api/home said: saved reports, keys, whether AI is on
let run = null; // the run that is going on, as /api/now describes it
let began = 0; // when it began, by this device's clock
let shown = null; // the report on screen
let example = false; // true while the example plays or is on screen

// ------------------------------------------------------------ the office

const office = new Office(document.querySelector('.room canvas'), Object.entries(AGENTS).map(([id, { row }]) => ({ id, row })));
const labels = Object.fromEntries(Object.entries(DESKS).map(([id, { x, y }]) => [id,
  el('button', { type: 'button', cls: 'desk', style: { '--x': x, '--y': y }, onclick: () => openAgent(id) }, el('span', {}, AGENTS[id].name))]));
document.querySelector('.desks').append(...Object.values(labels));
const say = (text) => { if ($('now').textContent !== text) $('now').textContent = text; };
const progress = new Progress(office, labels, say);

function fit() {
  const beside = matchMedia('(min-width: 900px), (orientation: landscape) and (max-height: 520px)').matches;
  const tallest = beside ? innerHeight - document.querySelector('.now').offsetHeight : innerHeight * (innerWidth >= 600 ? 0.7 : 0.62);
  document.querySelector('.room').style.setProperty('--tallest', `${Math.max(tallest, 304)}px`);
  office.resize();
}
const dark = matchMedia('(prefers-color-scheme: dark)');
const night = () => { office.night = dark.matches; };
dark.addEventListener('change', night);
addEventListener('resize', fit);

let goHome = 0;
function everyoneToTheirDesk(after) {
  clearTimeout(goHome);
  goHome = setTimeout(() => {
    office.busy = false; progress.clear();
    for (const id of Object.keys(AGENTS)) office.set(id, { go: id });
  }, after);
}

/** Shows one of the four panels under the office. */
function panel(name) {
  for (const id of ['door', 'idle', 'busy']) $(id).hidden = id !== name;
}
function trouble(text = '') { $('trouble').hidden = !text; $('trouble').textContent = text; }
const problem = (error) => (error.status === 401 ? askPassword() : trouble(error.message));

// ------------------------------------------------------------ following the work

function follow(now) {
  if (!run || run.id !== now.id) { // a new run, started here or on another device
    clearTimeout(goHome); progress.clear(); office.busy = true; office.notes = [];
    began = Date.now() - now.seconds * 1000;
    $('leave').textContent = example ? 'This is a recording with invented news. A real briefing takes several minutes.'
      : info.hosted ? 'You can close this page. Your agents go on working, and the result will be here.'
        : 'You can close this page. Your agents go on working as long as the InsightHub window stays open.';
    panel('busy'); trouble(); say(now.question ? `At work on your question: ${now.question}` : 'Everyone is at work on the briefing.');
  }
  run = now;
  progress.update(now);
  $('stop').disabled = now.stopping; $('stop').textContent = now.stopping ? 'Stopping' : example ? 'Skip to the report' : 'Stop';
  if (now.stopping) say('Stopping. What they are doing right now still has to finish.');
}

async function finish(ended) {
  const { id } = run;
  run = null; panel('idle'); everyoneToTheirDesk(12000);
  await refresh(id);
  if (info.saved.some((r) => r.id === id)) { say('Done. Everything is in the report.'); return; }
  const how = ended?.id === id ? ended : { problem: 'InsightHub was closed or restarted while they worked.' };
  say(how.status === 'stopped' ? 'You stopped the agents.' : 'The agents had to stop.');
  if (how.status !== 'stopped') trouble(`This run ended early. ${how.problem}`);
}

let timer = 0, lost = false;
async function look() {
  clearTimeout(timer);
  let wait = LOOK_AGAIN.idle;
  try {
    const now = await get('/api/now');
    if (lost) { lost = false; trouble(); }
    if (now.run) { if (!example) follow(now.run); wait = LOOK_AGAIN.busy; }
    else if (run && !example) await finish(now.ended);
  } catch (error) {
    if (error.status === 401) return askPassword();
    lost = true; wait = LOOK_AGAIN.lost;
    trouble(`${error.message} ${info?.hosted ? 'It may be waking up, which takes about a minute.' : 'Is the InsightHub window still open on the computer?'}`);
  }
  if (!document.hidden) timer = setTimeout(look, wait);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden && info) look(); });

setInterval(() => {
  if (!run) { $('clock').textContent = ''; return; }
  const seconds = Math.max(0, Math.floor((Date.now() - began) / 1000)), all = progress.agents.length;
  $('clock').textContent = `${all ? `${progress.finished} of ${all}  ` : ''}${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}, 1000);

async function work(body) {
  if (run) return;
  trouble(); leaveExample();
  try {
    await send('/api/runs', body);
    scrollTo({ top: 0, behavior: smooth() }); say('Calling everyone to work.');
    look();
  } catch (error) { problem(error); if (error.status === 409) look(); }
}

$('make').addEventListener('click', () => work({ agents: chosen().length === SPECIALISTS.length ? [] : chosen() }));
$('ask').addEventListener('submit', (event) => {
  event.preventDefault();
  const question = $('question').value.trim();
  if (question) { $('question').value = ''; $('question').blur(); work({ question }); }
});
$('ideas').append(...SUGGESTIONS.map((question) => el('button', { type: 'button', onclick: () => work({ question }) }, question)));
$('stop').addEventListener('click', () => {
  if (example) { unasked = false; return showExample(); }
  $('stop').disabled = true; send('/api/stop').then(look, problem);
});

const off = remember('off') ?? [];
$('crew').append(...SPECIALISTS.map((id) => el('label', {}, face(id), AGENTS[id].name, el('input', { type: 'checkbox', id: `crew-${id}`, checked: !off.includes(id) }))));
const chosen = () => SPECIALISTS.filter((id) => $(`crew-${id}`).checked);
$('choose').addEventListener('change', () => { remember('off', SPECIALISTS.filter((id) => !$(`crew-${id}`).checked)); explainBriefing(); });

function explainBriefing() {
  const n = chosen().length, last = info.saved.find((r) => !r.question && r.cost);
  $('make').disabled = !n;
  const who = n === SPECIALISTS.length ? 'All six agents' : plural(n, 'agent');
  const price = !info.ai ? '' : last ? ` The last one cost about ${money(last.cost)}.` : ' It uses your OpenAI credit, most likely well under $1.';
  const daily = info.daily_at ? ` It is also made by itself every day at ${info.daily_at}.` : '';
  $('cost').textContent = n ? `It covers yesterday, ${info.covers}. ${who} will work on it for several minutes.${price}${daily}` : 'Choose at least one agent below.';
  $('no-key').hidden = info.ai;
  $('no-key').replaceChildren('There is no OpenAI key yet, so your agents pass on real headlines without analysis. ',
    info.keys ? el('button', { type: 'button', onclick: openSettings }, 'Add your key') : 'Add OPENAI_API_KEY in the settings of your hosting service.');
}

// ------------------------------------------------------------ reports

async function open(id, { scroll = true } = {}) {
  try {
    const report = await get(`/api/reports/${id}`);
    example = false; shown = report; drawReport($('report'), report);
    office.notes = report.stories.map((s) => AGENTS[s.agent].colour);
    if (scroll) { $('report').querySelector('h2').focus({ preventScroll: true }); $('report').scrollIntoView({ behavior: smooth(), block: 'start' }); }
  } catch (error) { problem(error); }
}

function welcome() {
  const step = (who, text) => el('li', {}, el('span', { cls: `faces${who.length === 1 ? ' one' : ''}` }, who.map(face)), el('p', {}, text));
  shown = null; $('report').className = 'start';
  $('report').replaceChildren(el('h2', {}, info ? 'Your agents are at their desks' : 'Eight agents, one briefing'), el('ol', {},
    step(SPECIALISTS, 'Six agents read news feeds, official sites and market data, each in its own field.'),
    step(['verification'], 'The source checker compares every sentence with its source and takes out what the source doesn’t say.'),
    step(['main'], 'The main agent writes one report, with facts, analysis and forecasts kept apart.')),
  info && el('button', { type: 'button', onclick: () => playExample() }, 'See an example first') || '');
}

/** Gets the list of saved reports again, and shows the given one if it is there, or the newest if nothing is on screen. */
async function refresh(show) {
  info = await get('/api/home');
  explainBriefing();
  const saved = info.saved.map((r) => r.id);
  if (saved.includes(show)) await open(show);
  else if (example) { /* leave it on screen */ }
  else if (!saved.length) welcome();
  else if (!shown || !saved.includes(shown.id)) await open(saved[0], { scroll: false });
}

function drawSaved() {
  const remove = async (event, id) => {
    if (!event.target.dataset.sure) { event.target.dataset.sure = 1; event.target.textContent = 'Sure?'; return; }
    try { await send(`/api/reports/${id}`, {}, 'DELETE'); await refresh(); drawSaved(); } catch (error) { $('saved').close(); problem(error); }
  };
  const when = (iso) => new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  $('saved-list').replaceChildren(...(info.saved.length ? info.saved.map((r) => el('li', {},
    el('button', { type: 'button', onclick: () => { $('saved').close(); open(r.id); } }, el('b', {}, r.question || `Briefing for ${r.period}`), `${when(r.made)}, ${plural(r.findings, 'finding')}`),
    el('button', { type: 'button', 'aria-label': `Delete ${r.question || r.period}`, onclick: (event) => remove(event, r.id) }, 'Delete')))
    : [el('li', { cls: 'hint' }, 'Nothing yet. Every briefing and answer is kept here.')]));
}

// ------------------------------------------------------------ the example: a recorded run with invented news

let playing = [], unasked = false; // unasked: it began by itself, so it must not move the page while someone reads
/** The demo brings the recording along as a script, because a page opened with a double-click may not read files. */
const recording = async () => window.RECORDING ?? (await fetch('example.json')).json();
async function playExample(byItself = false) {
  const recorded = await recording();
  if (byItself && (example || run)) return;
  leaveExample(); example = true; unasked = byItself; trouble();
  const doing = {};
  playing = recorded.steps.map(({ at, agent, step }) => setTimeout(() => {
    doing[agent] = step;
    follow({ id: 'example', question: null, agents: SPECIALISTS, seconds: 0, stopping: false, doing: { ...doing } });
  }, at));
  playing.push(setTimeout(() => showExample(recorded), recorded.steps.at(-1).at + 2500));
  if (!unasked) scrollTo({ top: 0, behavior: smooth() });
}
async function showExample(recorded) {
  playing.forEach(clearTimeout);
  recorded ??= await recording();
  run = null; everyoneToTheirDesk(6000); say('Done. This is what a report looks like.');
  panel(info ? 'idle' : 'door');
  shown = recorded.report; drawReport($('report'), shown, { example: true });
  office.notes = shown.stories.map((s) => AGENTS[s.agent].colour);
  $('play').textContent = 'Play it again';
  if (!unasked) $('report').scrollIntoView({ behavior: smooth(), block: 'start' });
}
function leaveExample() { if (example) { example = false; playing.forEach(clearTimeout); shown = null; } }

// ------------------------------------------------------------ sheets

function openAgent(id) {
  const agent = AGENTS[id], box = $('agent'), mine = shown?.stories.filter((s) => s.agent === id) ?? [];
  box.replaceChildren(
    el('form', { method: 'dialog' }, el('button', { 'aria-label': 'Close', cls: 'x' }, '×')),
    el('div', { cls: 'who' }, face(id), el('div', {}, el('h2', { id: 'agent-name' }, agent.name), el('p', { cls: 'hint' }, agent.about))),
    run ? el('p', {}, el('b', {}, 'Right now: '), progress.words(id)) : '',
    ...(mine.length ? [el('h3', {}, 'From the report on screen'), el('ul', { id: 'agent-stories' }, mine.map((s) => el('li', {},
      el('button', { type: 'button', onclick: () => { box.close(); goToStory(s.id); } }, s.headline))))] : []),
    info && !run && SPECIALISTS.includes(id) ? el('button', { type: 'button', cls: 'go', onclick: () => { box.close(); work({ agents: [id] }); } }, `Send only ${agent.name} to work`) : '');
  box.showModal();
}

function openSettings() {
  drawSettings(info, () => refresh().catch(problem));
  $('settings').showModal();
}
$('open-saved').addEventListener('click', () => { drawSaved(); $('saved').showModal(); });
$('open-settings').addEventListener('click', openSettings);
$('open-about').addEventListener('click', () => $('about').showModal());
for (const box of document.querySelectorAll('dialog')) box.addEventListener('click', (event) => { if (event.target === box) box.close(); }); // a tap beside it closes it

// ------------------------------------------------------------ on the home screen

const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
$('install').hidden = installed;
$('install-how').textContent = /iPhone|iPad/.test(navigator.userAgent)
  ? 'In Safari, tap the Share button, then “Add to Home Screen”. InsightHub then opens like any other app.'
  : 'On an iPhone, open this page in Safari, tap the Share button, then “Add to Home Screen”. On Android, open the menu in Chrome and tap “Add to Home screen”.';
addEventListener('beforeinstallprompt', (event) => {
  event.preventDefault();
  $('install-app').hidden = false; $('install-how').hidden = true;
  $('install-app').onclick = async () => { $('about').close(); event.prompt(); if ((await event.userChoice).outcome === 'accepted') $('install').hidden = true; };
});

// ------------------------------------------------------------ the door

function askPassword() {
  clearTimeout(timer);
  info = null; run = null; panel('door');
  $('open-saved').hidden = $('open-settings').hidden = $('sign-out').hidden = true;
  if (!example) welcome();
  say('Everyone is at their desk.');
}
$('door').addEventListener('submit', async (event) => {
  event.preventDefault(); trouble();
  try { await send('/api/sign-in', { password: $('password').value }); $('password').value = ''; leaveExample(); await enter(); } catch (error) { trouble(error.message); $('password').select(); }
});
$('play').addEventListener('click', () => playExample());
$('sign-out').addEventListener('click', async () => { await send('/api/sign-out').catch(() => {}); $('about').close(); askPassword(); });

async function enter() {
  await refresh();
  $('open-saved').hidden = false; $('open-settings').hidden = !info.keys; $('sign-out').hidden = !!info.keys;
  panel('idle'); say('Everyone is at their desk.');
  look();
}

async function start() {
  if (DEMO) {
    panel('door'); say('Everyone is at their desk.');
    if (location.protocol === 'file:') document.querySelector('#play + .hint').append(' To start InsightHub itself, double-click “Start InsightHub.bat”.');
    if (smooth() === 'smooth') setTimeout(() => playExample(true).catch(() => {}), 1500); // not for people who asked for less motion
    return;
  }
  try {
    const { may_enter: mayEnter } = await get('/api/hello');
    if (mayEnter) await enter(); else askPassword();
    trouble();
  } catch (error) { trouble(`${error.message} Trying again.`); setTimeout(start, LOOK_AGAIN.lost); }
}

if (!DEMO) navigator.serviceWorker?.register('sw.js').catch(() => {}); // so that a closed InsightHub can say how to start it
night(); fit(); welcome();
office.start().then(fit, () => say('The office picture did not load. The agents still work.'));
start();
