import { button, esc, icon, modal } from './ui.mjs';
import qrcode from './vendor/qrcode.mjs';

// Encode the URL locally. The private hostname and ride data never go to a QR service.
export function phonePanel(s) {
  const base = s.agenda.remoteBase || (location.protocol === 'https:' ? location.origin : null);
  let card = '';
  if (base) {
    const url = new URL('/remote', base).href;
    const qr = qrcode(0, 'M');
    qr.addData(url);
    qr.make();
    card =
      '<div class="remote-code"><img alt="Phone remote QR code" width="205" height="205" src="' +
      qr.createDataURL(6, 24) +
      '"><span>' +
      esc(url) +
      '</span></div>';
  }
  modal(
    'Phone remote',
    card +
      '<p>' +
      (base
        ? 'Scan with your phone or iPad. Keep both devices on the same private network.'
        : 'This server is local to your computer. To connect a second device, set up private HTTPS first.') +
      '</p>' +
      '<p>Start the ride on your Mac. Your second screen shows live numbers, gear controls and pause and resume. Finish on the Mac.</p>' +
      (!s.settings.mirror
        ? '<p class="notice">Enable the phone remote in Ride settings first.</p>'
        : '') +
      '<div class="row split">' +
      button('useRemote', 'Use this screen as remote', 'textbutton') +
      button('close', icon('check') + 'Done', 'primary') +
      '</div>',
  );
}
