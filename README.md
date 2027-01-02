# Viro

Viro is a free indoor cycling app for your smart trainer. You ride real roads, a fantasy valley or any GPX route you import, with workouts and gears. Nine real roads come built in, from Swiss lakes and passes to a lap of Lanzarote. [Download the Mac app](#download-the-app), or run Viro in your web browser to add a phone remote and a coach. No account, no subscription, and your rides stay on your own computer.

![Climbing the cobbled Tremola to the Gotthard Pass: the rider from behind, live power, heart rate, cadence, speed and gear at the bottom, the road profile at the top right](docs/images/ride-tremola.webp)

| | |
| --- | --- |
| ![Climbing the Furka Pass](docs/images/ride-furka.webp) | ![Aurora Valley, a fictional loop under the northern lights](docs/images/ride-aurora.webp) |
| The Furka Pass, built from Swiss survey data | Aurora Valley, a fictional night loop |
| ![Riding along the cliffs in the north of Lanzarote, high above the sea](docs/images/ride-lanzarote.webp) | ![Riding between Lake Geneva and the terraced vineyards of Lavaux](docs/images/ride-leman.webp) |
| Lanzarote, a 175 km lap of the island | Lake Geneva, past the vineyards of Lavaux |

![The home screen: today's workout, a Connect trainer button and ten courses to choose from](docs/images/home.webp)

> **Status: beta.** Viro is young and still changing, so expect rough edges. It is one person’s project, shared in the hope that it is useful. Read [What you need](#what-you-need) to see what has been tested.

## Contents

- [Download the app](#download-the-app)
- [What you need](#what-you-need)
- [Getting started on a Mac](#getting-started-on-a-mac)
- [Windows and Linux](#windows-and-linux)
- [Riding](#riding)
- [Your own AI as a coach](#your-own-ai-as-a-coach)
- [After the ride](#after-the-ride)
- [Troubleshooting](#troubleshooting)
- [Privacy](#privacy)
- [Roadmap, feedback and contributing](#roadmap-feedback-and-contributing)
- [Credits and licence](#credits-and-licence)

## Download the app

The Viro app is the quickest way to ride. It needs no Chrome, no Terminal and no setup: open it, pair your trainer and pedal.

**Mac** (macOS 14 or newer, Apple silicon or Intel)

1. Open the [latest release](https://github.com/Quentin-Gigon/viro/releases/latest) and download the file that ends in **-mac.dmg**.
2. Open the downloaded file and drag **Viro** onto **Applications**.
3. Open **Viro** from your Applications folder.
   - **The first time, macOS says it could not verify the app.** Viro is not yet signed with an Apple developer certificate. Click **Done**. Open **System Settings → Privacy & Security**, scroll down to **Security**, and click **Open Anyway** next to the message about Viro. Confirm with your password or Touch ID. You only do this once.
   - **Or use Terminal instead.** Once Viro is in Applications, this line tells macOS to skip its download check for Viro only. Use it only for a copy you downloaded from this project, and again after each update:

     ```sh
     xattr -dr com.apple.quarantine /Applications/Viro.app
     ```
4. Click **Connect trainer** and allow Bluetooth when your Mac asks. Then follow steps 5 to 7 of [Getting started on a Mac](#getting-started-on-a-mac).

**iPhone and iPad:** not available to download yet. Apple only lets apps onto iPhone and iPad through TestFlight and the App Store, and Viro is not there yet. It is [planned](#roadmap-feedback-and-contributing). If you have a Mac with Xcode, you can already [put the app on your own device](ios/README.md#install-on-your-own-iphone-or-ipad) with a free Apple Account. Such an app runs for 7 days, then you install it again.

**What the app does and does not do.** The app holds the whole of Viro: the courses, workouts, gears, ERG, ride history and FIT, TCX and ZWO files. Your rides are saved inside the app on your device, and the app sends nothing to the internet unless you connect [your own AI](#your-own-ai-as-a-coach) and ask it. A phone on the same Wi-Fi can be the [remote](#phone-remote). Two things need Viro’s own server and are missing from the app: [sessions from a coach](#if-you-have-a-coach) and **Send to Strava**. To put a ride on Strava from the app, download its FIT file and upload it at strava.com. For those two, [run Viro in your browser](#getting-started-on-a-mac) instead. The app can also show your own Viro server: press **Command-comma** on a Mac (or double-tap with two fingers on iPhone and iPad) and choose **Use my own server…**.

The app is new. It has passed the automated tests and has had one real ride so far: a 45-minute workout in ERG on a Wahoo KICKR CORE. Please [say how it went](#roadmap-feedback-and-contributing) on your trainer.

## What you need

- **A smart trainer with Bluetooth.** Viro talks to trainers over the standard Bluetooth fitness protocol (called FTMS), which most trainers from the last few years support. A trainer that only reports power can still record a ride, but Viro cannot change its resistance.
- **A computer** to run Viro and show the ride. Today that means **a Mac**. See [Windows and Linux](#windows-and-linux).
- **The [Viro app](#download-the-app), or Google Chrome or Microsoft Edge** on that computer. The app and these browsers can talk to Bluetooth devices. Safari and Firefox cannot, so they can show Viro but cannot pair a trainer.
- Optional: a Bluetooth heart-rate strap, Zwift Ride or OpenBikeControl handlebar buttons, and a phone to use as a [remote](#phone-remote).

### What has been tested

Be aware of how far testing goes today:

- **On real hardware:** Viro is developed and ridden on a Mac with a Wahoo KICKR CORE and Zwift Ride handlebars.
- **Only against a simulated trainer:** everything else, including reconnecting after a dropout and the handlebar buttons other than the shifters and Y. The automated tests drive Viro in Chrome with a simulated trainer, heart-rate strap and handlebars. Other trainer brands, Edge, and Windows or Linux have not been tried.
- **Zwift-style virtual shifting is experimental.** On a trainer that speaks Zwift’s own protocol (Zwift Hub, KICKR CORE with Zwift Cog), Viro offers 24 virtual gears. This has only been tested against a simulated trainer so far. On every other trainer, or if anything goes wrong, Viro uses its 18 simulated gears instead, without pausing your ride.

If you ride Viro on other equipment, please [tell us how it went](#roadmap-feedback-and-contributing).

## Getting started on a Mac

This runs Viro in your browser, with its own small server on your Mac. It adds the phone remote, sessions from a coach and Send to Strava. If you only want to ride, [the app](#download-the-app) is simpler.

You do not need to know Terminal or git. The first start takes about five minutes.

1. **Install Google Chrome** from [google.com/chrome](https://www.google.com/chrome/) if you do not have it. Microsoft Edge works too.
2. **Download Viro.** At the top of this page, click the green **Code** button, then **Download ZIP**. Your Mac unzips it into your Downloads folder as **viro-main**. If it stays a `.zip` file, double-click it. Move the **viro-main** folder somewhere it can stay, for example your Documents folder.
3. **Start Viro.** Open the folder and double-click **Start Viro** (it may show as **Start Viro.command**).
   - **The first time, macOS blocks it**, because Viro is not from the App Store. Click **Done** (or **OK**). Open **System Settings → Privacy & Security**, scroll down to **Security**, and click **Open Anyway** next to the message about Start Viro. Confirm with your password or Touch ID, then choose **Open Anyway** again. You only do this once.
   - **If your Mac offers to install the “command line developer tools”**, click **Install** and wait for it to finish (several minutes). Viro needs the Python that comes with them. Then double-click **Start Viro** again. The Terminal window explains this too.
4. **Viro opens.** A Terminal window says “Viro is running”, and Chrome opens Viro at `http://localhost:8791/`. **Keep the Terminal window open while you ride.** It is the part of Viro that saves your rides. The first time, it also fetches the landscapes of the courses (about 400 MB). To try the app without a trainer, click **Preview**. Preview never saves anything.
5. **Pair your trainer.**
   - Close Zwift, the Wahoo app and any other app that might be connected to the trainer. A trainer talks to one app at a time.
   - Pedal a few strokes to wake the trainer.
   - Click **Connect trainer**. Chrome lists nearby devices. Choose your trainer (not your handlebars) and click **Pair**.
   - The ride starts when Viro sees your power. Pedal.
6. **Ride.** For your first ride, choose **Flat road** under the workout (the mode button). Pedal gently, check that power and cadence show, try a shift, and pause once to check that the resistance lets go.
7. **Finish.** Click the red stop button, then **Finish & save**. You can add how hard it felt and a note.

**To stop Viro**, close the Terminal window. If it asks whether to terminate the running process, click **Terminate**. **Next time**, double-click **Start Viro** again.

For a short pairing test you do not want to keep, a ride under a minute offers **Discard short pairing test** when you finish.

Comfortable with Terminal? You can also run `python3 bridge/server.py` from the folder and open [localhost:8791](http://localhost:8791/). Run `python3 tools/landscapes.py` once to fetch the landscapes. There is also a bicycle menu-bar app; see the [developer guide](docs/development.md).

## Windows and Linux

**Not yet supported.** There is no start button for them, and nobody has tested them.

Viro is a web page plus a small Python program, so it may work. If you are comfortable with a terminal and want to try: install Python 3.9 or newer, run `python3 tools/landscapes.py` once and then `python3 bridge/server.py` from the folder, and open `http://localhost:8791/` in Chrome or Edge. On Windows, first run `py -m pip install tzdata` and then `py bridge\server.py`. On Linux, Chrome’s Bluetooth support may need to be switched on in `chrome://flags`. Please [report what happens](https://github.com/Quentin-Gigon/viro/issues/new/choose).

**iPhone and iPad:** Safari cannot talk to Bluetooth trainers. Phones work well as a [remote](#phone-remote). There is a native iPhone and iPad app in the source code, but it has to be built with Xcode; it is not in the App Store. See [ios/README.md](ios/README.md).

## Riding

### Modes

Choose a mode with the mode button on the home screen (it shows **Terrain** or **Flat road**).

- **Flat road:** the trainer stays flat. You choose the effort with the gears.
- **Terrain:** you feel the hills. **Ride settings → Hill feel** sets how much of the real gradient you feel.
- **ERG:** for workouts with power targets. The trainer holds the target power for you, whatever gear or cadence. Start pedalling before the first block.
- **Sensors only:** Viro records but never changes the resistance. Use this if another app controls the trainer.

**Switch ERG on or off during a ride** with the **ERG** button next to the gears, **B** on Zwift Ride handlebars, the **E** key or the phone remote. Switched on in a ride without targets, ERG holds about the power you were just riding (at least 100 W), and the − and + buttons change it by 5 W. Switched off, you ride with gears again and the workout targets stay on screen as a guide. The switch lasts for that ride. It is not available in **Sensors only** mode, where Viro never controls the trainer.

### Gears

Shift with the **−** and **+** buttons, the arrow keys, the phone remote, or Zwift Ride handlebar shifters. In ERG, the same buttons lower or raise the target by 5 watts. See [What has been tested](#what-has-been-tested) about virtual shifting.

### Controls

Everything you need during a ride is on the handlebars, the keyboard and your phone, so you never have to get off the bike to reach the screen.

<!-- Written by tools/controls_table.mjs. Change studio/actions.mjs instead. -->

| What it does | Zwift Ride handlebars | Keyboard | Phone remote |
| --- | --- | --- | --- |
| Pause the ride, or carry on | A | **Space** | Pause ride · Resume ride |
| Shift easier (in ERG: 5 W less) | Left shifters or left paddle | **←** **↓** **−** | − |
| Shift harder (in ERG: 5 W more) | Right shifters or right paddle | **→** **↑** **+** | + |
| Switch ERG on or off | B | **E** | ERG |
| Lower the target by 5 W | D-pad down | **,** |  |
| Raise the target by 5 W | D-pad up | **.** |  |
| Go to the next workout step | D-pad right, twice | **N**, twice | Next step |
| Change the view | Y | **C** | Change view |
| Behind, rider’s eyes, side, front or drone view |  | **1 to 5** |  |
| Hide or show the panels | Z | **H** | Hide panels · Show panels |
| Switch chimes and spoken cues on or off | D-pad left | **M** | Cues |
| Finish and save | Orange button, twice | **Q**, twice | Finish ride |
| Pause only |  | **Esc** |  |
| Full screen |  | **F** |  |
| Show this list |  | **?** |  |

<!-- End of the controls table -->

**Twice** means press it again within a few seconds. A stray press never skips a step or ends your ride. On the phone, Viro asks first.

The same list is in Viro: choose **Devices → Controls**, or press **?** during a ride. With your handlebars paired, press any button there and its row lights up, so you can check your own bars. Either orange button works, and Viro leaves the on/off buttons alone. OpenBikeControl buttons can shift, change the target, go to the next step, pause, switch ERG, change the view and hide the panels.

### Pausing and carrying on

Viro pauses by itself when you stop pedalling (after 6 seconds, or 2 seconds in ERG), when the trainer or its power signal drops out, and when Viro is hidden. Rolling down a hill on a free ride does not count as stopping. **To carry on, just pedal.** After about a second the ride goes on, starting from a light load. **A** on the handlebars, **Space** and **Resume** on the screen or phone work too.

A pause you choose yourself waits until you carry on yourself. If you would rather press Resume every time, switch off **Ride settings → Carry on by pedalling after an automatic pause**.

**If the trainer drops out**, Viro keeps calling it back for up to 10 minutes, so you do not have to pair it again. As soon as it answers, Viro first eases the resistance, and then you pedal to carry on. Until then the trainer may hold its last resistance. If the pedals feel heavy, stop pedalling. A heart-rate strap or handlebars that drop out come back by themselves too, and your ride goes on meanwhile.

### Views and the camera

![Three camera views of the same bend: rider's eyes, side and drone](docs/images/cameras.webp)

Five views: behind the rider (the default), the rider’s eyes, side, front and drone. **C**, the camera button and **Y** on Zwift Ride handlebars go to the next one, and **1** to **5** pick one.

Viro remembers your view on each device. On a slower computer, choose **Light 3D** or **Map and workout only** in **Ride settings → Scenery**.

### Your best ride as a ghost

![Climbing the Furka Pass 25 m behind the ghost of an earlier ride, which has a blue mark above its head](docs/images/ghost.webp)

Ride a course again, and your best ride on it comes along as a pale ghost. The ride panel says how far you are ahead or behind, and a blue line on the road profile shows where the ghost is. Your best ride is the one that reached the end of the course in the shortest time. [How the ghost works](docs/ride-details.md#your-best-ride-as-a-ghost)

### Workouts and ERG

The **Workouts** tab has a library of rides, from a 20-minute easy spin to longer endurance and tempo sessions. You can build your own workout block by block, or import a `.zwo` file (the workout format Zwift uses). Set your FTP (the power you can hold for about an hour) in **Ride settings** first, because workout targets are based on it. If you do not know it, ride the **Ramp test** in the library: the power goes up every minute until you cannot hold it, and Viro [works out your FTP](docs/ride-details.md#finding-your-ftp-the-ramp-test) from that. Click **Load workout**, then pair and ride. Choose **ERG** if you want the trainer to hold the targets for you, or switch it on and off as you ride.

### Phone remote

![Choosing a ride on the phone, the remote during the ride, and Viro itself on a phone](docs/images/phone.webp)

Your phone can run the whole ride. Choose a workout and a course on it and press **Start ride**. During the ride it shows your power, heart rate, cadence and time, and has every [control](#controls) you need, from shifting and ERG to pausing, carrying on and finishing. Afterwards you can start the next one. After you open Viro, you need the rider screen just once, to connect the trainer.

Click **Phone remote** on the home screen. In the Viro app, scan the code with your phone on the same Wi-Fi: no account and nothing to install. If you run Viro in your browser instead, a second window on the same computer works straight away, and a real phone needs a free private link with Tailscale: see [Phone remote](docs/phone-remote.md).

### If you have a coach

Viro can show a dated session that a coach (or you, wearing your coach hat) publishes to your computer. See [Coach delivery and private hosting](docs/coach.md). **The coach suggests, you decide.** On a rest day or an easy day, the home screen says what the coach suggests, but **Start** is always there. Every mode, both gear systems and the ERG switch work on every day, and you can pick any other workout. A coach’s power ceiling or heart-rate limit shows as an alert, never as a lock. Every trainer ride still goes to the coach’s history.

### Courses and your own routes

| Course | Distance | Climbing | The road |
| --- | ---: | ---: | --- |
| **Zürich Lakefront** | 12.9 km | 36 m | From Bürkliplatz along the lake to Küsnacht and back |
| **Lake Geneva** | 28.9 km | 185 m | From the Château de Chillon below the vineyards of Lavaux to Lausanne |
| **Lake Biel** | 40.9 km | 223 m | A lap of the lake, by La Neuveville and Erlach |
| **Buchenegg** | 3.8 km | 290 m | From Adliswil, the short climb above Zürich |
| **Chasseral** | 18.5 km | 1,119 m | From La Neuveville on Lake Biel to the hotel near the top |
| **Grosse Scheidegg** | 17.8 km | 1,374 m | From Meiringen past Rosenlaui, with ramps of up to 17% |
| **Gotthard Tremola** | 12.4 km | 936 m | From Airolo, over the cobbles and hairpins of the old pass road |
| **Furka Pass** | 12.3 km | 890 m | From Realp |
| **Lanzarote** | 175.2 km | 2,480 m | A lap of the volcanic island, on the bike course of its Ironman triathlon |
| **Aurora Valley** | 10 km | 98 m | A fictional loop under the northern lights |

The climbs and Lake Geneva are one-way. At the end you turn round and ride back.

The roads, distances and climbs come from OpenStreetMap and from the height models of Switzerland and Spain. The landscape is built from survey data and aerial photos too: the ground, the bends, the houses, the woods and the walls beside the road stand where they really stand. Small things are made up, such as windows, garden plants and what is written above a shop ([what is measured and what is not](studio/survey/README.md)). Aurora Valley and your own GPX routes have drawn scenery.

**Your own route:** click **Import GPX** on the home screen and choose a `.gpx` file (for example exported from Strava, Komoot or Garmin). It must be one continuous track between 100 m and 600 km. If the file has no elevations, the route is flat. The course stays on your home screen until you press **Remove this course**. It is kept in that browser and not uploaded anywhere.

More detail on modes, gears, scenery and recording: [How Viro rides, saves and records](docs/ride-details.md).

## Your own AI as a coach

Do you already use ChatGPT or Claude? Press **Connect ChatGPT or Claude** on the home screen, say what you feel like and how long you have, and your AI writes the workout in your own watts. You look at it, ask for a change if you like, and ride it.

- **ChatGPT:** sign in and use the plan you already pay for, or use an API key.
- **Claude:** use an API key from the Claude Console, which is billed apart from a Claude subscription. Anthropic does not let other apps use Claude Pro or Max.

This is optional, and Viro takes no money for it. An AI can be wrong and is no doctor, so look at the targets before you ride. [More about it](docs/ai-coach.md), including exactly what is sent.

## After the ride

![The ride summary with time, distance, power, a power graph and the Download FIT button](docs/images/summary.webp)

- **Download the ride file.** The summary has **Download FIT**. You can also open any ride later from the **History** tab. FIT is the file Strava, Garmin Connect and most training apps accept. TCX is there for older tools.
- **Delete a ride** you don’t want to keep, such as a false start: **Delete ride** is on the ride summary and on each ride in **History**. It removes the ride from your log and, if you use a coach, from the coach’s history. A copy already on Strava stays there.
- **Upload to Strava by hand.** Go to [strava.com/upload/select](https://www.strava.com/upload/select) and choose the FIT file. Strava files it as a Virtual Ride. Rides on the built-in roads include the course map, so Strava draws the route. You can turn that off in **Ride settings**.
- **Optional: Send to Strava.** With a one-time setup, a **Send to Strava** button uploads the ride for you, from the summary or later from **History**. It needs your own free Strava API app and a small settings file, and it works only with the Strava account that created that app. When Strava asks, leave **Upload your activities** ticked. If Strava refuses a ride, Viro shows Strava’s reason and the next step (connect again, try again, or upload the FIT by hand). A ride Strava already has counts as sent. **Ride settings** shows the connected account and can disconnect it or connect again. See [Send to Strava](docs/strava.md).

## Troubleshooting

**Viro cannot find my trainer.** Another app probably holds it. A trainer connects to one app at a time. Quit Zwift, Wahoo, TrainerRoad, MyWhoosh and similar apps on every device nearby, including phones and tablets. Then pedal to wake the trainer and click **Connect trainer** again. Choose the trainer, not the handlebars.

**There is no Connect trainer button, or it says the browser has no Bluetooth.** You are probably in Safari or Firefox. Open `http://localhost:8791/` in Chrome or Edge instead.

**The trainer is no longer paired after I reloaded the page.** In the Viro app, press **Reconnect trainer**: the app remembers the devices you paired, also the next time you open it. In Chrome and Edge this is normal. Reloading the page drops the Bluetooth connection, and the browser wants you to choose the trainer again. Avoid reloading during a ride. If it happens, Viro keeps an interrupted ride: open **History** to resume it or save what you rode.

**The trainer dropped out in the middle of a ride.** Viro pauses and [calls it back by itself](#pausing-and-carrying-on). Pedal to wake the trainer, and close any app that may have taken it, on every device nearby. If it still does not come back, click **Choose the trainer again** on the pause screen. Your ride so far is safe.

**I want to close the laptop.** Pause or finish the ride first. Closing the lid, switching apps or hiding the window pauses Viro and can drop Bluetooth, and a trainer that loses its connection may keep its last resistance. If resistance feels wrong, stop pedalling and give the trainer a moment to let go. When you come back, Viro reconnects to the trainer. Then pedal to carry on.

**Start Viro says another program may be using port 8791.** Viro may already be running in another Terminal window, or another app uses that port. Close other Terminal windows running Viro and try again. The message shows where the log file is.

**macOS will not open Start Viro.** Follow step 3 of [Getting started](#getting-started-on-a-mac): **System Settings → Privacy & Security → Open Anyway**.

Still stuck? [Report a problem](https://github.com/Quentin-Gigon/viro/issues/new/choose).

## Privacy

- **Your rides stay on your computer.** They are saved in a folder on the computer that runs Viro (on a Mac: `~/Library/Application Support/SihlRide`). Viro has no account and no cloud.
- **The Viro app keeps your rides inside the app** on your device, and its own pages cannot reach the internet. Only the app itself can, to ask your own AI once you have connected one. Deleting the app deletes its rides, so download the FIT files you want to keep.
- **Your settings and workouts stay in your browser.**
- **Nothing is uploaded unless you choose to.** Viro only sends a ride to Strava when you press **Send to Strava**, and only if you set that up yourself. Otherwise rides leave your computer only when you download a file and upload it somewhere.
- **Your own AI is asked only when you press the button.** It then gets what you typed, your FTP and weight, your coach’s advice for today and a summary of your last 12 rides with your notes. [The details](docs/ai-coach.md#what-is-sent-and-where-the-key-is).
- **No tracking.** Viro has no analytics, ads or telemetry. The app only connects to your own computer and, if you set them up, Strava and your own AI. Spoken workout cues use your browser’s speech voices, and some voices are an online service, so turn spoken cues off in **Ride settings** if you prefer.
- **Imported GPX routes** stay in your browser until you remove them.
- The Viro server only accepts connections from the same computer, unless you set up the private Tailscale link for the phone remote.

## Roadmap, feedback and contributing

**Next up:** a signed Mac app that opens without the security step, Viro for iPhone and iPad on TestFlight and then the App Store, testing on more trainers, a start button for Windows and Linux, and making Zwift-style virtual shifting reliable on real trainers.

**Found a problem or have an idea?** [Open an issue](https://github.com/Quentin-Gigon/viro/issues/new/choose). The forms ask what you did, what you expected and which trainer and computer you use. You do not need to be technical.

**Want to help with code, testing or docs?** Read [CONTRIBUTING.md](CONTRIBUTING.md). The [developer guide](docs/development.md) explains how Viro is built and how to run the tests. Changes are listed in the [changelog](CHANGELOG.md).

## Credits and licence

Viro builds on [Golden Hour Ride](https://github.com/jamiemarsland/golden-hour-ride) by Jamie Marsland. It uses [Three.js](https://threejs.org), the Barlow typeface, Poly Haven surface textures, and map and height data from [OpenStreetMap contributors, swisstopo and Spain’s national mapping agency](studio/routes/SOURCES.md). Full attributions are in [credits.txt](studio/credits.txt).

Viro is free software under the [MIT licence](LICENSE). Keep the [attributions](studio/credits.txt), included dependency licences and [course data terms](studio/routes/SOURCES.md) with copies. Product names such as Zwift, Wahoo, KICKR, Strava and Garmin only identify compatible equipment and services, and Ironman only names the race whose course Lanzarote follows. Viro is an independent project, not affiliated with any of them.
