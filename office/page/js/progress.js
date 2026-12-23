// Shows what every agent is doing: in the office, on its desk, in the status line and in the list below.
// The server sends the latest step of each agent. Only what changed since the last time is shown.

import { AGENTS, SPECIALISTS } from './agents.js';
import { $, el, face, plural } from './dom.js';

const findings = (n) => plural(n, 'finding');
const IN_WORDS = {
  waiting: () => 'Next up',
  collecting: () => 'Reading the news feeds',
  choosing: ({ total }) => `Choosing from ${plural(total, 'item')}`,
  reading: ({ total }) => `Reading ${plural(total, 'article')}`,
  writing: ({ detail }) => detail,
  finished: ({ total }) => (total ? findings(total) : 'Nothing that matters'),
  failed: () => 'Stopped with an error',
};
const CHECKER_IN_WORDS = {
  checking: ({ done, total }) => `Checked ${done} of ${findings(total)}`,
  finished: ({ done, total }) => `${done} of ${findings(total)} stand`,
};
const MAIN_IN_WORDS = {
  planning: () => 'Choosing who works on this',
  waiting: () => 'Waiting for the others',
  merging: () => 'Joining stories that two agents found',
  writing: ({ total }) => `Writing the report from ${findings(total)}`,
  finished: () => 'The report is ready',
};
const inWords = (id, step) => ({ verification: CHECKER_IN_WORDS, main: MAIN_IN_WORDS }[id] ?? IN_WORDS)[step?.doing]?.(step) ?? 'Waiting for the others';

export class Progress {
  /** labels: the desk buttons by agent id. say: writes the line under the office. */
  constructor(office, labels, say) {
    Object.assign(this, { office, labels, say });
    this.clear();
  }

  clear() {
    this.steps = {}; this.rows = {}; this.agents = [];
    for (const id of Object.keys(AGENTS)) this.label(id, 'at the desk');
  }

  label(id, text) { this.labels[id].setAttribute('aria-label', `${AGENTS[id].name}: ${text}`); }

  words(id) { return inWords(id, this.steps[id]); }

  /** run: what /api/now says about the run that is going on. */
  update(run) {
    this.agents = SPECIALISTS.filter((id) => run.agents.includes(id));
    const steps = { ...Object.fromEntries(this.agents.map((id) => [id, { doing: 'waiting' }])), ...run.doing };
    const joined = Object.keys(this.steps).length > 0; // false when the page opens in the middle of a run
    const changed = Object.keys(steps).filter((id) => JSON.stringify(steps[id]) !== JSON.stringify(this.steps[id]));
    for (const id of changed) {
      const before = this.steps[id]; this.steps[id] = steps[id];
      this.label(id, this.words(id));
      this.show(id, steps[id], before?.doing !== steps[id].doing, joined);
    }
    this.list();
  }

  /** isNew: the agent started something else. live: the page saw what came before, so people can walk over to each other. */
  show(id, step, isNew, live) {
    const { office } = this, { name } = AGENTS[id], { doing, done = 0, total = 0, detail = '' } = step;
    if (id === 'main') {
      if (doing === 'planning') { office.set(id, { go: id, act: 'read', sign: 'wait' }); this.say('The main agent is choosing who works on this.'); }
      if (doing === 'waiting') office.set(id, { go: id, act: 'sit' });
      if (doing === 'merging') { office.set(id, { go: id, act: 'read', sign: 'paper' }); this.say('The main agent is joining stories that two agents found.'); }
      if (doing === 'writing') {
        if (live) office.set('verification', { go: 'atMain', sign: 'paper', count: total, hold: 1.2 }, { go: 'verification' });
        office.set(id, { go: id, act: 'type', sign: 'write' }); this.say(`The main agent is writing the report from ${findings(total)}.`);
      }
      if (doing === 'finished') office.set(id, { go: id, sign: 'check' });
    } else if (id === 'verification') {
      if (doing === 'checking') { office.set(id, { go: id, act: 'read', sign: 'search', count: total - done }); this.say(`The source checker is comparing ${findings(total)} with their sources.`); }
      if (doing === 'finished') { office.set(id, { go: id, sign: 'check' }); this.say(`The source checker is done: ${done} of ${findings(total)} stand.`); }
    } else {
      if (doing === 'waiting') office.set(id, { go: id, sign: 'wait' });
      if (['collecting', 'choosing', 'reading'].includes(doing)) {
        if (isNew) office.set(id, { go: id, act: 'read', sign: 'search' });
        if (isNew && doing === 'collecting') this.say(`${name} is reading the news feeds.`);
      }
      if (doing === 'writing') {
        if (isNew) office.set(id, { go: id, act: 'type', sign: 'write' });
        if (detail) this.say(`${name}: ${detail}`);
      }
      if (doing === 'finished') {
        if (total && live) office.set(id, { go: 'atChecker', sign: 'paper', count: total, hold: 1.4 }, { go: 'lounge', sign: 'check', drop: true });
        else office.set(id, { go: 'lounge' });
        this.say(total ? `${name} hands ${findings(total)} to the source checker.` : `${name} found nothing that matters.`);
      }
      if (doing === 'failed') { office.set(id, { go: id, sign: 'alert' }); this.say(`${name} stopped with an error. The others go on.`); }
    }
  }

  list() {
    const everyone = [...this.agents, 'verification', 'main'];
    if (everyone.join() !== Object.keys(this.rows).join()) {
      this.rows = Object.fromEntries(everyone.map((id) => [id, el('span')]));
      $('progress').replaceChildren(...everyone.map((id) => el('li', {}, face(id), el('b', {}, AGENTS[id].name), this.rows[id])));
    }
    for (const id of everyone) if (this.rows[id].textContent !== this.words(id)) this.rows[id].textContent = this.words(id);
  }

  /** How many of the specialists are done, for the clock. */
  get finished() { return this.agents.filter((id) => ['finished', 'failed'].includes(this.steps[id]?.doing)).length; }
}
