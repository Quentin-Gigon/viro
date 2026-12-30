# Phone remote

With the phone remote you choose a ride, start it and control it from your phone, so you can stay on the bike.

**Before a ride**, the phone shows what is chosen on the home screen of Viro. Change the **workout** (from your coach, your own or from the library), the **course** or the **trainer mode**, and the rider screen follows. Then press **Start ride** and pedal. Viro puts no load on the trainer until you do.

Each time you open Viro in Chrome or Edge, connect the trainer once on the rider screen, because the list of Bluetooth devices only opens for a click there. After that the phone is enough, for the next ride too. The Viro app remembers your trainer, so there you do this only before your first ride. If the trainer went to sleep in between, the button says **Reconnect and start**. In ERG it says **Reconnect trainer**, and you press **Start ride** once the trainer is back. When Viro cannot start the ride, for example because your coach changed the plan, the phone says why.

**During a ride**, the phone shows power, heart rate, cadence and time, and has the controls you need:

- **Pause ride** and **Resume ride**. While the ride is paused, the phone says why. Resume waits until the trainer is connected.
- **−** and **+** to shift, or to change the target by 5 W in ERG.
- **ERG** on or off. Hidden in Sensors only mode.
- **Next step** in a workout. Tap it twice.
- **Change view**, **Hide panels** and **Cues**, for the rider screen.
- **Finish ride**. The phone asks first, then saves the ride and shows the result. You can start the next one straight away. If you are typing a note on the rider screen, save it first: the phone does not throw it away.

Creating and importing workouts, importing a GPX route, **Preview** and **Ride settings** stay on the rider screen.

![Choosing a ride on the phone, the remote during the ride, and Viro itself on a phone](images/phone.webp)

## In the Viro app

1. Put your phone on the same Wi-Fi as the computer or iPad that runs Viro.
2. In Viro, choose **Phone remote** on the home screen. If your Mac asks whether Viro may accept incoming connections, choose **Allow**.
3. Scan the code with your phone’s camera and open the link. Viro then says **Phone connected**.
4. Choose your ride and start it, on the phone or in Viro.

The phone shows the home screen only while Viro is in front on the other device. If the page keeps waiting, bring Viro to the front there.

The code changes each time you open Viro, so scan it again after a restart. Your phone may lock its screen as usual; unlock it and the page carries on. To avoid that, set a longer **Auto-Lock** for the ride. Some guest, hotel and gym networks keep devices apart. If the page does not open there, use your phone’s hotspot for both.

The link is plain HTTP inside your own network, and nothing goes over the internet. Viro only listens after you open **Phone remote**, and stops when you quit. The phone gets the remote’s page, the names of your workouts and courses, and the current ride, but not your history or settings. Anyone with the code can press the buttons until you quit Viro, so do not share it. On a network you do not trust, someone could read the link’s traffic.

## In your browser, on the same computer

The Viro server only listens on the computer it runs on. A second browser window on that computer can be a remote straight away: open `http://localhost:8791/remote`.

## In your browser, with your phone

Your phone cannot reach `localhost` on your computer. To use a real phone you need a private, secure link between the two. Viro supports [Tailscale](https://tailscale.com) for this. Tailscale is free for personal use, and only devices signed in to your own Tailscale account can open the remote.

This setup uses Terminal. The full steps, with the security notes, are in [Coach delivery and private hosting → Add a private phone remote](coach.md#add-a-private-phone-remote). In short:

1. Install Tailscale on the computer and the phone and sign in to the same account. Turn on HTTPS in the Tailscale admin console.
2. In Terminal, from the Viro folder, run `python3 bridge/private_config.py --https 9443`. It writes a private settings file and prints your private address.
3. Restart Viro, then run `tailscale serve --bg --https=9443 127.0.0.1:8791`.
4. Open the printed address on the computer, choose **Phone remote** and scan the QR code with your phone.

Turn the remote off any time in **Ride settings → Allow phone remote**. Keep Tailscale Funnel and any public port forwarding off.
