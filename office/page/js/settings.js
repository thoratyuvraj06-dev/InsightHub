// Keys and the phone password. The server only offers these on the computer that InsightHub runs on.

import { $, el } from './dom.js';
import { send } from './server.js';

const KEYS = [
  ['OPENAI_API_KEY', 'OpenAI key', 'Turns on analysis, checking by a second AI, and better answers. OpenAI charges you for what you use.', 'https://platform.openai.com/api-keys'],
  ['FRED_API_KEY', 'FRED key', 'US interest rates, inflation and jobs. Free.', 'https://fred.stlouisfed.org/docs/api/api_key.html'],
  ['FOOTBALL_DATA_TOKEN', 'football-data.org key', 'Football scores and league tables. Free.', 'https://www.football-data.org/client/register'],
  ['CRICKET_API_KEY', 'CricketData key', 'Cricket scores. Free for 100 requests a day.', 'https://cricketdata.org/signup.aspx'],
];

/** One box to paste into, with a button that saves it and says whether it works. */
function setting({ name, title, about, get, added, changed }) {
  const said = el('p', { cls: 'said', role: 'status' }, added ? 'Added.' : '');
  const box = el('input', { type: 'password', id: name, autocomplete: 'off', required: true, placeholder: added ? 'Paste a new one to replace it' : '' });
  const button = el('button', { type: 'submit' }, 'Save');
  const save = async (value) => {
    button.disabled = true; said.className = 'said'; said.textContent = value && name !== 'APP_PASSWORD' ? 'Trying it' : 'Saving';
    try {
      const { works, message } = await send('/api/settings', { name, value });
      said.textContent = message; said.classList.toggle('wrong', !works);
      if (works) { box.value = ''; changed(message); }
    } catch (error) { said.textContent = error.message; said.classList.add('wrong'); }
    button.disabled = false;
  };
  return el('form', { cls: 'setting', onsubmit: (event) => { event.preventDefault(); save(box.value.trim()); } },
    el('label', { for: name }, title), el('p', { cls: 'hint' }, about, get && [' ', el('a', { href: get, target: '_blank', rel: 'noopener' }, 'Get one')]),
    el('div', { cls: 'field' }, box, button), said,
    added && el('button', { type: 'button', cls: 'quiet', onclick: () => save('') }, 'Remove it'));
}

function phone({ address, ready, restart }, changed) {
  const how = ready && address
    ? ['On a phone that uses the same Wi-Fi, open ', el('b', {}, address), ' and sign in with your password. Then add it to the home screen: About tells you how.']
    : restart ? ['Your password is saved. Close the black InsightHub window and start InsightHub again. After that, this page shows the address for your phone.']
      : ['Choose a password, and you can open InsightHub on a phone that uses the same Wi-Fi while this computer is on.'];
  return [
    el('h3', {}, 'On your phone'), el('p', {}, how),
    setting({ name: 'APP_PASSWORD', title: ready || restart ? 'Change the password' : 'Password', about: 'At least 8 characters. Use one that you don’t use anywhere else.', added: false, changed }),
    el('p', { cls: 'hint' }, 'To use InsightHub away from home, put it online. The steps are in README.md, under “Put it online”.'),
  ];
}

/** info: what /api/home says. changed: called after something was saved. */
export function drawSettings(info, changed) {
  $('settings-body').replaceChildren(
    ...KEYS.map(([name, title, about, get]) => setting({ name, title, about, get, added: info.keys[name], changed })),
    ...phone(info.phone, changed),
    el('p', { cls: 'hint' }, 'Keys and the password are kept on this computer, outside the project folder. They never appear on this page again.'));
}
