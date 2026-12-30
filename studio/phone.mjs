import { $, button, esc, icon, modal } from './ui.mjs';
import { api } from './data.mjs';
import qrcode from './vendor/qrcode.mjs';

// Encode the URL on this device. The private hostname and ride data never go to a QR service.
function code(url, label) {
  const qr = qrcode(0, 'M');
  qr.addData(url);
  qr.make();
  return (
    '<div class="remote-code"><img alt="Phone remote QR code" width="205" height="205" src="' +
    qr.createDataURL(6, 24) +
    '"><span>' +
    esc(label) +
    '</span></div>'
  );
}
// The Viro app answers a phone on the same Wi-Fi by itself: no server, account or cable.
export async function appPhonePanel(s) {
  modal(
    'Phone remote',
    '<div id="phoneCode"></div><p id="phoneState" role="status">Getting the code ready…</p>' +
      '<p>Scan the code with your phone’s camera. Both devices need the same Wi-Fi. If your Mac asks about incoming connections, choose Allow.</p>' +
      '<p>Choose and start a ride on the phone or here. The first time, connect the trainer on this screen. During a ride the phone shows live numbers and the controls: shift, ERG, pause, resume, next step, view and finish.</p>' +
      (!s.settings.mirror
        ? '<p class="notice">Turn on “Allow phone remote” in Ride settings first.</p>'
        : '') +
      '<div class="row split"><span></span>' +
      button('close', icon('check') + 'Done', 'primary') +
      '</div>',
  );
  const box = $('phoneCode');
  let shown = null;
  // Closing the panel or opening another one takes the box out of view and ends the loop.
  while (box.isConnected && $('sheet').open) {
    let state;
    try {
      state = await api('remote', {}, 3000);
    } catch {
      state = { error: 'Viro could not start the phone remote. Close this and try again.' };
    }
    if (!box.isConnected) return;
    const url = state.url || '';
    if (url !== shown) {
      box.innerHTML = url ? code(url, url.split('#')[0]) : '';
      shown = url;
    }
    const line = state.phone
      ? 'Phone connected. Choose your ride there or here.'
      : state.error || (url ? 'Waiting for your phone…' : 'Getting the code ready…');
    if ($('phoneState').textContent !== line) $('phoneState').textContent = line;
    await new Promise((resolve) => setTimeout(resolve, url ? 1000 : 250));
  }
}
export function phonePanel(s) {
  const base = s.agenda.remoteBase || (location.protocol === 'https:' ? location.origin : null);
  let card = '';
  if (base) {
    const url = new URL('/remote', base).href;
    card = code(url, url);
  }
  modal(
    'Phone remote',
    card +
      '<p>' +
      (base
        ? 'Scan with your phone or iPad. Keep both devices on the same private network.'
        : 'This server is local to your computer. To connect a second device, set up private HTTPS first.') +
      '</p>' +
      '<p>Choose and start a ride on the phone or here. The first time, connect the trainer on this screen. During a ride the phone shows live numbers and the controls: shift, ERG, pause, resume, next step, view and finish.</p>' +
      (!s.settings.mirror
        ? '<p class="notice">Turn on “Allow phone remote” in Ride settings first.</p>'
        : '') +
      '<div class="row split">' +
      button('useRemote', 'Use this screen as remote', 'textbutton') +
      button('close', icon('check') + 'Done', 'primary') +
      '</div>',
  );
}
