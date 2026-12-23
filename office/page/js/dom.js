// Small helpers for building the page.

import { AGENTS } from './agents.js';

export const $ = (id) => document.getElementById(id);

/** Makes an element. Text always goes in as text, so nothing from the web can become part of the page. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'style') for (const [name, v] of Object.entries(value)) node.style.setProperty(name, v);
    else node.setAttribute(key === 'cls' ? 'class' : key, value === true ? '' : value);
  }
  node.append(...children.flat(3).filter((child) => child !== null && child !== undefined && child !== false && child !== ''));
  return node;
}

export const face = (id) => el('span', { cls: 'face', style: { '--row': AGENTS[id].row } });
export const plural = (n, one, many = `${one}s`) => `${n.toLocaleString('en-US')} ${n === 1 ? one : many}`;
export const names = (list) => new Intl.ListFormat('en').format(list);
export const money = (dollars) => (dollars < 0.01 ? 'less than 1 cent' : `$${dollars.toFixed(2)}`);
export const smooth = () => (matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth');

/** A link to a source, named after its publisher. The example's sources are invented, so there is nothing to open. */
export const link = ({ url, name, title }) => (/^https:\/\/[^/]+\.example(?:\/|$)/.test(url)
  ? el('span', { cls: 'invented', title: 'An invented source' }, name)
  : el('a', { href: url, target: '_blank', rel: 'noopener', title }, name));

/** Puts text on the clipboard. The second way is for a phone on the home Wi-Fi, where the first one is not allowed. */
export async function copy(text) {
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  const box = el('textarea', { cls: 'away', 'aria-hidden': 'true' });
  box.value = text; document.body.append(box); box.select();
  const done = document.execCommand('copy'); box.remove();
  if (!done) throw new Error('Copying is not allowed here');
}

/** Something small to remember in this browser. Without a value it reads. */
export function remember(key, value) {
  try {
    if (value === undefined) return JSON.parse(localStorage.getItem(`insighthub.${key}`));
    localStorage.setItem(`insighthub.${key}`, JSON.stringify(value));
  } catch { /* private windows may refuse */ }
  return null;
}
