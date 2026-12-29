// The Controls screen: what every handlebar button, key and phone button does, from the list in actions.mjs.
// While it is open, pressing a handlebar button lights up its row, so riders can check their own bars.
import { $, button, esc, icon, modal } from './ui.mjs';
import { controlRows } from './actions.mjs';

const keys = (row) => row.keys.map((k) => '<kbd>' + esc(k) + '</kbd>').join(' ') + (row.twice && row.keys.length ? ' twice' : '');
export function showControls(bars) {
  modal(
    'Controls',
    `<p id="controlHeard" role="status">${
      bars.ready
        ? 'Press a button on your handlebars and its row lights up. During a ride it also does its job.'
        : 'Pair Zwift Ride handlebars under <b>Devices</b> to use their buttons.'
    }</p>
    <table class="controls"><thead><tr><th>What it does</th><th>Zwift Ride</th><th>Keyboard</th><th>Phone</th></tr></thead>
    <tbody>${controlRows()
      .map(
        (r) =>
          `<tr data-control="${r.id}"${r.bars || r.phone ? '' : ' class="keys-only"'}><th scope="row">${esc(r.does)}</th><td>${esc(r.bars)}</td><td>${keys(r)}</td><td>${esc(r.phone)}</td></tr>`,
      )
      .join('')}</tbody></table>
    <p class="sub">Either orange button works. Viro leaves the on/off buttons alone. OpenBikeControl buttons do what they are set to send: shift, target, next step, pause, ERG, view and panels.</p>
    <div class="row split"><span></span>${button('close', icon('check') + 'Done', 'primary')}</div>`,
    'wide',
  );
}
/** Show which handlebar button Viro just heard, if the Controls screen is open. */
export function heard(name, action) {
  const status = $('controlHeard');
  if (!status || !$('sheet').open) return;
  for (const row of document.querySelectorAll('.controls tr.heard')) row.classList.remove('heard');
  const row = action && document.querySelector('.controls tr[data-control="' + action + '"]');
  row?.classList.add('heard');
  row?.scrollIntoView({ block: 'nearest' });
  const does = row?.querySelector('th').textContent;
  const label = name ? name.charAt(0).toUpperCase() + name.slice(1) : 'Button';
  status.textContent = label + (does ? ': ' + does.charAt(0).toLowerCase() + does.slice(1) + '.' : ': Viro leaves this one alone.');
}
