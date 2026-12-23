# Phone remote

The phone remote shows power, heart rate, cadence and time, and lets you shift, pause, switch ERG on or off, or change the camera view from a second screen. The ERG button is hidden in Sensors only mode. Only the rider screen can resume or finish a ride.

![The phone layout and the phone remote](images/phone.webp)

## In the Viro app

1. Put your phone on the same Wi-Fi as the computer or iPad that runs Viro.
2. In Viro, choose **Phone remote** on the home screen. If your Mac asks whether Viro may accept incoming connections, choose **Allow**.
3. Scan the code with your phone’s camera and open the link. Viro then says **Phone connected**.
4. Start your ride.

The code changes each time you open Viro, so scan it again after a restart. Your phone may lock its screen as usual; unlock it and the page carries on. To avoid that, set a longer **Auto-Lock** for the ride. Some guest, hotel and gym networks keep devices apart. If the page does not open there, use your phone’s hotspot for both.

The link is plain HTTP inside your own network, and nothing goes over the internet. Viro only listens after you open **Phone remote**, and stops when you quit. The phone gets the remote’s page and the current ride, not your history or settings. Anyone with the code can press the buttons until you quit Viro, so do not share it. On a network you do not trust, someone could read the link’s traffic.

## In your browser, on the same computer

The Viro server only listens on the computer it runs on. A second browser window on that computer can be a remote straight away: open `http://localhost:8791/remote`.

## In your browser, with your phone

Your phone cannot reach `localhost` on your computer. To use a real phone you need a private, secure link between the two. Viro supports [Tailscale](https://tailscale.com) for this. Tailscale is free for personal use, and only devices signed in to your own Tailscale account can open the remote.

This setup uses Terminal. The full steps, with the security notes, are in [Coach delivery and private hosting → Add a private phone remote](coach.md#add-a-private-phone-remote). In short:

1. Install Tailscale on the computer and the phone and sign in to the same account. Turn on HTTPS in the Tailscale admin console.
2. In Terminal, from the Viro folder, run `python3 bridge/private_config.py --https 9443`. It writes a private settings file and prints your private address.
3. Restart Viro, then run `tailscale serve --bg --https=9443 127.0.0.1:8791`.
4. Open the printed address on the computer, choose **Phone remote** and scan the QR code with your phone.

Turn the remote off any time in **Ride settings → Allow phone remote during rides**. Keep Tailscale Funnel and any public port forwarding off.
