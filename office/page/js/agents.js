// The eight people in the office. Their ids are the agents' names in Python, see insighthub/schemas.py.
// `row` is the person's place on img/cast.png.

export const AGENTS = {
  daily_news: { name: 'Daily news', row: 4, colour: '#8a6a2f', about: 'Yesterday’s most important events in India, the United States and the rest of the world.' },
  political: { name: 'Politics', row: 1, colour: '#2f55b0', about: 'Indian politics, every state and union territory, and world politics.' },
  financial: { name: 'Markets', row: 2, colour: '#0f7a55', about: 'Stock markets, central banks, inflation, oil, gold, currencies and trade, and how they affect each other.' },
  immigration: { name: 'Immigration', row: 3, colour: '#0f7f86', about: 'US immigration for students and workers: F-1, OPT, H-1B, visas and consulates.' },
  sports: { name: 'Sports', row: 0, colour: '#cf4a10', about: 'Cricket and football: results, league tables, transfers and what’s next.' },
  additional: { name: 'Tech and more', row: 5, colour: '#7b2fa8', about: 'Technology and AI, business, science, health, the environment, education and cybersecurity.' },
  verification: { name: 'Source checker', row: 6, colour: '#2c6b57', about: 'Compares every sentence with the source it cites and takes out what the source doesn’t say.' },
  main: { name: 'Main agent', row: 7, colour: '#a32a52', about: 'Decides who works on what, joins stories that two agents found, and writes the report.' },
};

export const SPECIALISTS = ['daily_news', 'political', 'financial', 'immigration', 'sports', 'additional'];

export const SUGGESTIONS = [
  'What are the latest F-1 and H-1B updates?',
  'How could US markets affect India?',
  'Which Indian states announced important policies?',
  'Today’s important cricket and football news',
  'What are the biggest AI developments this week?',
];
