# How Viro rides, saves and records: the details

The [README](../README.md) covers a first ride. This page holds the finer points for riders who want to know exactly what Viro does.

## Trainer modes

- **Flat road** keeps terrain resistance off. Use the gears to follow targets yourself. Virtual speed still follows the terrain.
- **Terrain** adds a configurable share of the road gradient. **Ride settings → Hill feel** controls how much. The simulation limits requested gradients to −5% to +8%.
- **ERG** asks the trainer to hold a structured power target. Start spinning before adding resistance. Power ramps in gently. Low cadence or missing power [pauses the ride](#pausing-and-carrying-on). ERG is only offered as a starting mode on a workout with a power target in every block.
- **Sensors only** records without changing trainer resistance. A trainer that reports Cycling Power without an FTMS control point uses this mode.

### Switching ERG during a ride

The **ERG** button beside the gears, **B** on Zwift Ride handlebars, the **E** key and the phone remote switch ERG on or off at any time in a ride, except in **Sensors only** mode, where Viro never controls the trainer. Coach-suggested easy days are no exception: the switch works there too.

- **ERG on** holds the current workout step’s target. In a ride or step without a target, it holds the average of your last few seconds of power, rounded to 5 W, at least 100 W (and at most 800 W; a coach’s ceiling is only an alert). The − and + buttons then change that target by 5 W.
- **ERG off** rides with gears on the ride’s road, starting from a light gear. A ride that started in ERG continues as Flat road. Workout targets stay on screen as guidance.
- Each switch first releases the trainer (level road, easiest Zwift gear), then takes it again in the new mode, the same way as pause and resume. ERG eases in from a light load.
- The choice lasts for that ride. A saved ride keeps the mode it started in.

Preview has no trainer output. Power and heart-rate ceilings in flat mode are alerts. A rider can exceed those numbers by pedalling harder. Stop for pain or an unexpected resistance change.

### The target

**D-pad up** and **down** on Zwift Ride handlebars and the **.** and **,** keys move the target of the workout by 5 W, up to 50 W above and 100 W below what the plan says, for the rest of the ride. In ERG the trainer follows, exactly as with the − and + buttons. With gears, only the number you ride to changes. A coach’s power ceiling applies to the plan, not to what you add yourself: you get an alert, not a limit.

## Pausing and carrying on

Viro pauses a ride by itself in these cases:

| What happened | When it pauses |
| --- | --- |
| You stopped pedalling | After 6 seconds without power, or 2 seconds in ERG |
| Your cadence dropped in ERG | After 2 seconds under 50 rpm, so that ERG cannot stall your legs |
| No power reading arrives | After about 3.5 seconds |
| The trainer disconnected | At once |
| Viro was hidden, or the computer slept | At once |

Another window in front of the Mac app does not hide it. The ride goes on, and the screen stays on until the ride is over.

**Rolling down a hill is riding too.** On a ride without a workout and without ERG you can rest your legs on a descent. The 6 seconds begin only when the road has levelled out and you are slower than about 11 km/h. In a workout the clock waits for your legs everywhere.

**Pedalling ends all of these pauses.** Viro waits for a second of steady power (and in ERG for at least 50 rpm), then carries on from a light load: at most gear 6 or its virtual equivalent, or an ERG target that climbs from 65 W. In the first 10 seconds after a start or a pause, slow legs or a moment without power do not pause the ride, so you have time to get up to speed. If your legs are slow in that time, ERG goes back to its light load and tries again.

**Some pauses wait for Resume** (**A**, **Space** or the button on the screen or phone):

- a pause you chose yourself, on any device
- while **Finish ride?** is open
- when the trainer refused or ignored a command

To press Resume every time, switch off **Ride settings → Carry on by pedalling after an automatic pause**.

Every pause first releases the trainer: a level road, the easiest gear on Zwift virtual shifting, and the standard pause command. If the trainer does not confirm that, Viro reconnects to ease it, and nothing carries on before that has worked.

### When the trainer drops out

Viro cannot reach a trainer that has disconnected, so the trainer decides what happens to its resistance. Some let go, others hold the last setting. If the pedals feel heavy, stop pedalling.

Viro pauses and calls the same trainer back for up to 10 minutes, without asking you to choose it again. If Viro had loaded the trainer, it eases it first and counts it as back only when the trainer confirms. A trainer that was not loaded gets no command at all. If nothing answers in that time, or you want another trainer, use **Choose the trainer again** on the pause screen.

This happens only during a ride. On the home screen Viro never reconnects by itself, so another app can use the trainer. **Reconnect trainer** there, or on the [phone](phone-remote.md), calls the trainer you used last without the list of devices. The Viro app still knows your trainer, strap and handlebars the next time you open it. Chrome and Edge forget them when the page is reloaded. To use a different one, choose it under **Devices**.

## Gears

A trainer that answers on Zwift’s own Bluetooth service (Zwift Hub, KICKR CORE with Zwift Cog) gets 24 virtual gears: Viro sends a gear ratio and the road slope, like Zwift’s virtual shifting. This is **experimental** and so far tested only against a simulated trainer. The Zwift protocol is unofficial and reverse engineered from public descriptions.

Other trainers, or a trainer that does not answer, get 18 simulated gears, sent as FTMS slope offsets. If the Zwift service stops answering mid-ride, Viro switches to simulated gears without pausing. **Ride settings → Simulated gears only** forces simulated gears. ERG always uses FTMS.

## Devices

**Devices** pairs an optional Bluetooth heart-rate strap and compatible Zwift Ride or OpenBikeControl buttons. Every button and what it does is under **Devices → Controls** and in the [README](../README.md#controls). A strap or handlebars that drop out during a ride come back by themselves, and the ride goes on meanwhile. Any that went to sleep between two rides come back when the next one starts, unless you disconnected them. Cadence comes from the trainer when available. Button firmware varies.

## Scenery and performance

**Ride settings → Scenery → Automatic** uses lighter 3D on phones, tablets and narrow windows. The camera follows the screen refresh rate between confirmed positions, and comes closer to you where a building or a bridge would get in its way. Reduce Motion (a system accessibility setting) removes camera sway and wind effects, and cuts between camera views instead of swooping. On a slower computer try **Light 3D** or **Map and workout only**. Scenery settings have no effect on the trainer or the recording clock.

## Courses

- Nine courses follow real roads: see the [list with distances and climbing](../README.md#courses-and-your-own-routes). Lake Biel and Lanzarote are laps, and Zürich Lakefront goes out and back. Lake Geneva and the climbs are one-way. Aurora Valley is a fictional loop under the northern lights.
- **At the end of a one-way course you turn round and ride back.** Viro slows you down to about 14 km/h for the turn. The map says **Way back** until you reach the start, where you turn again and the next lap begins. On a loop the next lap simply follows.
- Maps, distances, climbing profiles and grades use [OpenStreetMap and the height models of Switzerland and Spain](../studio/routes/SOURCES.md). The app provides no outdoor navigation.
- Every course except Aurora Valley and imported ones has a landscape built from survey data and aerial photos: the ground, the road with its lines and walls, the houses, the woods and single trees stand where they really stand. [What is measured and what is made up](../studio/survey/README.md#what-is-measured-and-what-is-not) lists the rest. If a landscape cannot be loaded, the course gets drawn scenery instead.
- A landscape appears some seconds after the start, and a little later the first time on a new computer or tablet, because its graphics card has to get ready. The ride already runs.
- Lanzarote is the bike course of the island’s Ironman triathlon as mapped in 2020. Viro measures 175.2 km and 2,480 m of climbing, and that map gives 180.2 km and 2,551 m. The organisers change the course from time to time, and Viro has nothing to do with the race.
- **Import GPX** takes a continuous track of 100 m to 600 km, with no gap over 3 km. Without complete elevations the route is flat. The course stays on the home screen until you press **Remove this course**, and its coordinates never leave the browser. Rides on it stay in your history. The same track imported twice is one course. A route that ends more than 250 m from its start is ridden there and back, like the climbs. Any other route counts as a loop. A ride saves its course name and virtual altitude.

## Your best ride as a ghost

When you ride a course again, your best ride on it comes along as a pale, see-through rider.

- **Your best ride** is the one that reached the end of the course in the shortest time: a full lap, or the top of a climb. As long as you have not got that far, it is the quickest over most of your longest ride there, so a short sprint does not count.
- The ghost repeats that ride second by second, a little to your left. It starts with you, waits while you are paused, and is gone where its ride ended. If it reaches the top of a climb before you, you meet it on its way down.
- The ride panel says how far you are ahead of it or behind. On the road profile and the map its mark is blue and yours is red. Further away, the ghost has a blue mark above its head.
- The type of ride, the workout and the gears make no difference. Viro looks through your last 100 rides. Imported GPX routes have no ghost, because Viro does not know which rides were on the same one.
- The ghost has no effect on the trainer or on what is recorded. **Ride settings → Show your best ride on the course as a ghost** switches it off.

## Workouts

**Workouts** contains a library, a block editor and a ZWO importer and exporter. Supported blocks include warm-ups, constant power, ramps, repeated intervals, free riding and cool-downs. Opening cues are carried across. Unsupported block types are reported. Confirm your FTP before importing or exporting percentage-based workouts. A [local coach](coach.md) can suggest sessions in fixed watts. Library workouts can be ridden on any day, whatever the coach suggests.

### Finding your FTP: the ramp test

**Workouts → Ramp test** works out your FTP, the number that sets the targets of every library workout. **Ride settings** links to it too.

- After five easy minutes, ERG starts at 46% of the FTP in your settings and adds 6% every minute.
- When you cannot hold it any longer, stop pedalling. In ERG, two seconds below 50 rpm are enough. Viro then drops the load to 65 W at once and moves on to a five-minute cool-down, instead of pausing the ride. For the first minute of it the ride does not pause even if you sit still. **Next step**, twice, also ends the ramp.
- Your FTP is 75% of your best minute, the usual rule for ramp tests. It shows during the cool-down and on the summary, where **Use … W** puts it into your settings. The ride keeps the result in **History**.

The result is an estimate. Riders with a strong sprint tend to come out too high, and steady long-distance riders too low. If workouts based on it feel clearly too hard or too easy, change the FTP by hand. If you give up in the first three steps, or finish all of them, Viro says that the figure is rough. Use it as the new starting point and take the test again.

The test also works with gears or with sensors only: keep to the rising target yourself, and stop pedalling when you cannot. It is an all-out effort, so take it healthy and rested, and stop if anything hurts.

### Settings

**Ride settings** control rider mass (also used for the W/kg beside your power), FTP, hill feel, scenery quality, chimes, spoken cues, the ghost of your best ride and phone remote access. These settings and personal workout templates live in this browser. Turn off spoken cues if you prefer to avoid system speech services.

## Saving

Rides are saved on the computer that runs the Viro server, in `~/Library/Application Support/SihlRide/rides.sqlite` by default. (SihlRide is Viro’s former name. The folder keeps it so existing installs keep working.) Set `SIHL_HOME` to choose another private folder. The server uses Europe/Zurich for plan dates. Set `SIHL_TIMEZONE` to choose another IANA time zone. Protect this folder and use a personal browser profile. The server listens only on this computer (loopback) and trusts anyone using it. Do not expose its port publicly.

The browser stores an interrupted ride in IndexedDB roughly every ten active seconds and on pause. Open **History** to save a partial activity, or resume the same eligible ride after reconnecting. Resume requires the same day, course and prescription. A changed plan, a skipped block or an imported GPX route leaves only the partial-save option. Clearing browser data removes unsent copies.

**Delete ride**, on the ride summary and on a ride opened from **History**, removes a saved ride from the server’s log and the coach’s history, and drops any local copy. Rides already on Strava stay there. If a finish happens while the server is unreachable, the browser retries when it reconnects or when you next open the app. A fresh live start checks the server. The optional service worker stores only public app assets for offline preview.

Hiding the page (switching tabs, minimising, closing the laptop lid) pauses a live ride. Come back and pedal to carry on. Leaving the page asks for confirmation. Viro releases the trainer before it drops the connection.

## Ride data and files

The ride log uses one sample per active second. Average power includes recorded zeros. Time on target means within 10 W or 10%, whichever is greater. Normalised power uses the fourth-power mean of 30-second rolling power, with a fresh window after interruptions. Speed, distance and ascent are virtual. The app never fabricates missing heart rate or cadence.

FIT is the main ride file: Strava files it as a Virtual Ride (cycling, virtual activity) and Garmin Connect as virtual cycling. TCX remains for other tools. Rides on the built-in roads carry the course’s map positions by default, so Strava and Garmin draw the route. Turn off **Ride settings → Add the course map to ride files and Strava** to leave them out. They are public course coordinates, never your location. On the one-way courses the line on the map goes there and back along the road, as you do. Aurora Valley and imported GPX rides have no positions. Both formats omit hardware serials. Uploads happen only when you press **Send to Strava** or upload a file yourself. Garmin Connect acceptance and hardware-specific behaviour still need a real-device check.
