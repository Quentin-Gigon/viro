# Phone remote

The phone remote shows power, heart rate, cadence and time, and lets you shift, pause, resume, switch ERG on or off, or change the camera view from a second screen. The ERG button is hidden in Sensors only mode. Only the rider screen can finish a ride.

When the ride is paused, the phone shows why and a **Resume ride** button. If the ride paused itself because you stopped pedalling, you can also just start pedalling again: see [Ride details](ride-details.md).

![The phone layout and the phone remote](images/phone.webp)

## On the same computer

The Viro server only listens on the computer it runs on. A second browser window on that computer can be a remote straight away: open `http://localhost:8791/remote`.

## On your phone

Your phone cannot reach `localhost` on your computer. To use a real phone you need a private, secure link between the two. Viro supports [Tailscale](https://tailscale.com) for this. Tailscale is free for personal use, and only devices signed in to your own Tailscale account can open the remote.

This setup uses Terminal. The full steps, with the security notes, are in [Coach delivery and private hosting → Add a private phone remote](coach.md#add-a-private-phone-remote). In short:

1. Install Tailscale on the computer and the phone and sign in to the same account. Turn on HTTPS in the Tailscale admin console.
2. In Terminal, from the Viro folder, run `python3 bridge/private_config.py --https 9443`. It writes a private settings file and prints your private address.
3. Restart Viro, then run `tailscale serve --bg --https=9443 127.0.0.1:8791`.
4. Open the printed address on the computer, choose **Phone remote** and scan the QR code with your phone.

Turn the remote off any time in **Ride settings → Allow phone remote during rides**. Keep Tailscale Funnel and any public port forwarding off.
