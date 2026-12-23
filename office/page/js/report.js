// Draws a finished report. The data comes from office/view.py.

import { AGENTS, SPECIALISTS } from './agents.js';
import { copy, el, face, link, money, names, plural, smooth } from './dom.js';

const stories = (n) => plural(n, 'story', 'stories');
const sources = (links) => (links.length ? el('span', { cls: 'sources' }, ' ', links.map(link)) : null);
const lower = (text) => text.charAt(0).toLowerCase() + text.slice(1);

export function goToStory(id) {
  const story = document.getElementById(`story-${id}`);
  if (!story) return;
  story.open = true;
  story.scrollIntoView({ behavior: smooth(), block: 'start' });
  story.classList.remove('lit'); requestAnimationFrame(() => story.classList.add('lit'));
}

/** The lines at the top. Each has a button to the story behind it, named after the agent that wrote it. */
function points(r, items) {
  const button = (id) => {
    const { name } = AGENTS[r.stories.find((s) => s.id === id).agent];
    return el('button', { type: 'button', onclick: () => goToStory(id), 'aria-label': `Go to the story from ${name}` }, name);
  };
  const oneEach = (ids) => ids.filter((id, n) => ids.findIndex((other) => agentOf(r, other) === agentOf(r, id)) === n);
  return items.map((p) => el('li', {}, p.text, ' ', oneEach(p.stories).map(button)));
}
const agentOf = (r, id) => r.stories.find((s) => s.id === id).agent;

/** Sentences of the same kind stay together under one label. */
function claims(story) {
  const groups = [];
  for (const claim of story.claims) {
    if (groups.at(-1)?.[0].label === claim.label) groups.at(-1).push(claim); else groups.push([claim]);
  }
  return groups.map((group) => {
    const { label } = group[0];
    return [
      el('dt', { cls: `kind ${label.toLowerCase()}` }, label === 'Fact' && group.length > 1 ? 'Facts' : label),
      el('dd', {}, el('ul', {}, group.map((c) => el('li', {}, c.text, sources(c.links),
        c.standing && c.standing !== 'Data' && el('span', { cls: 'standing' }, ` (${lower(c.standing)})`))))),
    ];
  });
}

function legal({ status, reason, links, facts }) {
  return [
    el('dt', { cls: 'kind' }, 'Status'), el('dd', {}, el('b', {}, `${status}. `), reason, sources(links)),
    facts.map(([name, value]) => [el('dt', { cls: 'kind' }, name), el('dd', {}, value)]),
  ];
}

function storyView(s) {
  const quotes = s.claims.flatMap((c) => c.quotes);
  return el('details', { cls: 'story', id: `story-${s.id}`, open: s.major || innerWidth >= 900 },
    el('summary', {}, el('h4', {}, s.headline), el('span', { cls: 'meta' },
      el('span', { cls: `grade ${s.confidence.toLowerCase()}` }, `${s.confidence} confidence`),
      s.legal && el('span', {}, s.legal.status), el('span', {}, s.date), el('span', {}, s.topic), s.major && el('span', {}, 'Major'),
      s.also.length > 0 && el('span', {}, `Also found by ${names(s.also.map((a) => AGENTS[a].name))}`))),
    el('dl', { cls: 'parts' },
      s.legal && legal(s.legal), claims(s),
      s.conflicts.map((c) => [el('dt', { cls: 'kind allegation' }, 'Sources disagree'),
        el('dd', {}, `On ${lower(c.point)}: `, c.versions.map((v, n) => [n > 0 && '; ', v.text, sources(v.links)]))]),
      s.affected && [el('dt', { cls: 'kind' }, 'Affects'), el('dd', {}, s.affected)],
      el('dt', { cls: 'kind' }, 'Checked'), el('dd', {}, [s.why, ...s.notes].join(' '))),
    quotes.length > 0 && el('details', { cls: 'quotes' }, el('summary', {}, 'Show the words that back this up'),
      el('ul', {}, quotes.map((q) => el('li', {}, el('q', {}, q.text), ' ', link(q))))));
}

function prices(r, example) {
  if (!r.prices.length) return null;
  const change = ({ change: c, note }) => (c === null ? el('td', { cls: 'note' }, note)
    : el('td', { cls: c > 0 ? 'up' : c < 0 ? 'down' : '' }, `${c > 0 ? '+' : c < 0 ? '−' : ''}${Math.abs(c).toFixed(2)}%`));
  return [
    el('table', { cls: 'numbers' },
      el('thead', {}, el('tr', {}, ['Market', 'Value', 'Change', 'Date'].map((t) => el('th', { scope: 'col' }, t)))),
      el('tbody', {}, r.prices.map((p) => el('tr', {}, el('td', {}, p.name), el('td', {}, p.value), change(p),
        el('td', {}, link({ url: p.link.url, name: p.date, title: `${p.name}, source: ${p.link.name}` })))))),
    el('p', { cls: 'hint' }, `Latest close or price, and the change from the close before.${example ? '' : ' Tap a date to open the source.'}`),
    r.moves.length > 0 && el('details', { cls: 'more' }, el('summary', {}, 'How markets have moved together'),
      el('p', { cls: 'hint' }, 'Measured from daily closes. It shows how prices moved, not why.'),
      el('ul', {}, r.moves.map((m) => el('li', {}, m.text, sources(m.links))))),
  ];
}

const leagueTables = (r) => r.tables.map((league) => el('details', { cls: 'more' }, el('summary', {}, `${league.name}: the table`),
  el('table', { cls: 'numbers league' },
    el('thead', {}, el('tr', {}, ['', 'Team', 'Played', 'Goals +/−', 'Points'].map((t) => el('th', { scope: 'col' }, t)))),
    el('tbody', {}, league.rows.map((row) => el('tr', {}, row.map((value) => el('td', {}, String(value))))))),
  el('p', { cls: 'hint' }, 'Source: ', link(league.link))));

const more = (title, items) => (items.length ? el('details', {}, el('summary', {}, `${title} (${items.length})`), el('ul', {}, items)) : null);
const aside = (r, kind, title, items) => (items.length ? el('section', { cls: 'aside' }, el('h3', { cls: `kind ${kind}` }, title), el('ul', {}, points(r, items))) : null);

/** The whole report as plain text, to paste into a message. */
export function asText(r) {
  const lines = [r.title, '', ...r.summary.map((p) => `- ${p.text}`)];
  for (const id of SPECIALISTS) {
    const mine = r.stories.filter((s) => s.agent === id);
    if (mine.length) lines.push('', AGENTS[id].name.toUpperCase());
    for (const s of mine) lines.push('', `${s.headline} (${s.date}, ${lower(s.confidence)} confidence)`,
      ...s.claims.map((c) => `- ${c.label}: ${c.text} ${[...new Set(c.links.map((l) => l.url))].join(' ')}`));
  }
  return lines.join('\n');
}

export function drawReport(box, r, { example = false } = {}) {
  const beats = SPECIALISTS.filter((id) => r.stories.some((s) => s.agent === id) || (id === 'financial' && r.prices.length));
  const some = !r.question && r.agents.length < SPECIALISTS.length ? `, made by ${names(r.agents.map((id) => AGENTS[id].name))} only` : '';
  const nothing = !r.stories.length && !r.prices.length;
  box.className = r.question ? 'answer' : '';
  box.replaceChildren(...[
    el('h2', { tabindex: '-1' }, r.title),
    el('p', { cls: 'hint' }, `${r.question ? `Covers ${r.period}. ` : ''}Written ${r.made}${some}. ${stories(r.stories.length)} from ${plural(r.collected, 'collected item')}.`,
      r.cost !== null && ` It cost about ${money(r.cost)}.`),
    example && el('p', { cls: 'notice' }, 'This is an example. Its news is invented, and so are the mistakes that the source checker takes out.'),
    !r.ai && !nothing && el('p', { cls: 'notice' }, r.question
      ? 'AI was off, so this is a list of related stories, not an answer. Add your OpenAI key in Settings to get an answer.'
      : 'Made without AI, so these are the publishers’ own words, without analysis.'),
    nothing && el('p', { cls: 'notice' }, 'Nothing could be reported. The reasons are at the end of this page.'),
    el('ul', { cls: 'points' }, points(r, r.summary)),
    r.not_answered.length > 0 && el('p', { cls: 'notice' }, el('b', {}, 'Not answered: '), r.not_answered.join(' ')),
    aside(r, 'analysis', 'How it fits together', r.connections),
    aside(r, 'forecast', 'What could come next', r.watch),
    beats.length > 1 && el('nav', { cls: 'jump', 'aria-label': 'Go to' }, beats.map((id) => el('button', {
      type: 'button', onclick: () => document.getElementById(`beat-${id}`).scrollIntoView({ behavior: smooth() }) }, face(id), AGENTS[id].name))),
    ...beats.map((id) => {
      const mine = r.stories.filter((s) => s.agent === id);
      return el('section', { cls: 'beat', id: `beat-${id}`, style: { '--colour': AGENTS[id].colour } },
        el('h3', {}, face(id), AGENTS[id].name, el('small', {}, stories(mine.length))),
        id === 'financial' && prices(r, example), id === 'immigration' && el('p', { cls: 'hint legal-note' }, r.immigration_note),
        mine.map(storyView), id === 'sports' && leagueTables(r));
    }),
    el('div', { cls: 'end' },
      more('Left out by the source checker', r.removed.map((x) => el('li', {}, el('b', {}, x.why), ` ${x.text}`))),
      more('Not covered', r.gaps.map((gap) => el('li', {}, gap))),
      el('button', { type: 'button', onclick: async (event) => {
        try { await copy(asText(r)); event.target.textContent = 'Copied'; } catch { event.target.textContent = 'Copying is blocked here'; }
      } }, 'Copy as text'),
      !example && el('a', { cls: 'button', href: `/api/reports/${r.id}/page`, download: '' }, 'Save as a web page')),
  ].filter(Boolean));
  if (nothing) box.querySelectorAll('.end details').forEach((part) => { part.open = true; });
}
