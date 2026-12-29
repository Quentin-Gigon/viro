// Writes the README's table of controls from the list the app itself uses (studio/actions.mjs).
//   node tools/controls_table.mjs           update README.md
//   node tools/controls_table.mjs --check   only say whether it is up to date
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { controlRows } from '../studio/actions.mjs';

const README = new URL('../README.md', import.meta.url);
const START = '<!-- Written by tools/controls_table.mjs. Change studio/actions.mjs instead. -->\n\n',
  END = '\n\n<!-- End of the controls table -->';

export function controlsTable() {
  const row = (r) =>
    [r.does, r.bars, r.keys.map((k) => '**' + k + '**').join(' ') + (r.twice && r.keys.length ? ', twice' : ''), r.phone];
  return [['What it does', 'Zwift Ride handlebars', 'Keyboard', 'Phone remote'], ['---', '---', '---', '---'], ...controlRows().map(row)]
    .map((cells) => '| ' + cells.join(' | ') + ' |')
    .join('\n');
}
/** The README with the current table in it. */
export function withTable(readme) {
  const from = readme.indexOf(START) + START.length,
    to = readme.indexOf(END);
  if (from < START.length || to < from) throw new Error('README.md has no place marked for the controls table.');
  return readme.slice(0, from) + controlsTable() + readme.slice(to);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const before = readFileSync(README, 'utf8'),
    after = withTable(before);
  if (before !== after && process.argv.includes('--check')) {
    console.error('Update the controls table with node tools/controls_table.mjs');
    process.exitCode = 1;
  } else {
    if (before !== after) writeFileSync(README, after);
    console.log('Controls table up to date.');
  }
}
