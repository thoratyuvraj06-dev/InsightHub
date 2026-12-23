// The page for when nothing answers: InsightHub is closed, or this device is offline.
// It opens InsightHub as soon as there is an answer.

const fromDisk = location.protocol === 'file:';
const here = fromDisk || ['127.0.0.1', 'localhost'].includes(location.hostname);
document.getElementById('here').hidden = !here;
document.getElementById('elsewhere').hidden = here;

async function tryAgain() {
  try { if ((await fetch('/api/hello')).ok) { location.replace('/'); return; } } catch { /* not yet */ }
  setTimeout(tryAgain, 2500);
}
if (!fromDisk) tryAgain();
