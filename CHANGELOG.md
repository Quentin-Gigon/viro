# Changelog

All notable changes to Viro are listed here. Dates are in YYYY-MM-DD format.

## Unreleased

### Your own AI as a coach

- **Connect the AI you already use.** **Add your AI coach** on the home screen connects your own ChatGPT or Claude. Say what you want to ride and how long you have, and it writes a workout in your own watts from your FTP and your recent rides. For ChatGPT you can sign in and use your plan, or use an API key. Claude needs an API key, because Anthropic does not let other apps use its subscriptions. Nothing is sent before you ask, and the key stays on your computer. [How it works and what is sent](docs/ai-coach.md).

### Riding and saving

- **The pairing window tells left from right.** Zwift Ride bars show up as two devices with the same name. In the Viro app the window now says which is the left one, the one to choose.
- **The real landscape no longer stays away when you use Viro’s own server.** A landscape asks for dozens of files at once and the server dropped some of them, so the course quietly showed the drawn scenery instead. The downloaded app on its own was not affected.

## 2027-01-02: Viro 0.4.0

### Courses

- **Five new Swiss courses, on real roads.** Two by the water: **Lake Geneva** from the Château de Chillon to Lausanne (28.9 km), and **Lake Biel** all the way round (40.9 km). Three climbs: the **Chasseral** (18.5 km, 1,119 m up), the **Grosse Scheidegg** (17.8 km, 1,374 m up) and the Gotthard Pass on the cobbles of the old **Tremola** road (12.4 km, 936 m up).
- **Lanzarote.** 175 km round the volcanic island with 2,480 m of climbing, on the bike course of its Ironman triathlon as mapped in 2020. You ride past lava and volcanoes, white villages and palms, the vines of La Geria in their pits of black ash, and the Atlantic.
- **The new courses ride through the real landscape.** Swiss and Canarian survey data and aerial photos give the ground, the bends, the houses with their roofs, every larger tree, the vineyards and the walls beside the road, all where they really stand. The road has its real width and lines, and the Tremola its cobbles, walls and stone posts. Small things are made up, such as windows, flowers and what is written above a shop. [What is measured and what is not](studio/survey/README.md) lists it all.
- **Course maps are aerial pictures.** The map of each real course, before and during a ride, now shows the lakes, woods, villages and mountains it runs through.
- **Imported GPX courses stay on the home screen** until you remove them, as many as you like. They used to be gone when you closed the tab. They are kept in the browser or in the app, and are not uploaded.

### What you see

- **A new rider.** The rider is now a whole person on a road bike, with a face, glasses and a helmet with vents, hands on the hoods, and legs that turn as fast as yours. The front view used to show a blank shape under the helmet.
- **The drone turns with the road.** It looks into a bend before you reach it. On the sharp corners of Zürich the road ahead stays in the picture, and the camera swings round more calmly.
- **In the stylised landscape, the front view has its own mountains.** It used to show a mirror image of the view ahead, so the same peaks and landmarks appeared twice. There is no longer a cut in the sky behind you either.
- Your shadow no longer darkens the shade of a tree a second time.

### Riding and saving

- **The ride no longer stands still while a landscape gets ready.** The first time a computer showed a landscape, its graphics card needed 2 to 13 seconds to prepare, and the ride clock, the buttons and the trainer waited for it. Now they carry on, and the landscape appears when it is ready.
- **The real landscape no longer stays away when you use Viro’s own server.** A landscape asks for dozens of files at once and the server dropped some of them, so the course quietly showed the drawn scenery instead. The downloaded app on its own was not affected.
- **The Mac app keeps the screen on while a ride is open.** It could go dark in the middle of a ride, because nobody touches the keyboard.
- **The app remembers your trainer.** In the Viro app you choose your trainer, heart-rate strap and handlebars once. After a reload, or the next time you open the app, **Reconnect trainer** is enough, on the screen or on the phone, and the strap and handlebars come back when the ride starts. Chrome and Edge do not allow this and still ask after a reload.
- **A nearly full disk no longer empties the home screen.** Viro’s server could not even read your plan and your rides then. Now it can, and if the ride log really cannot be opened, the home screen says so. A ride that could not be saved stays in the browser and is sent again later, as before.

### Good to know

- The new climbs are steeper than the ones before them. The limits on your trainer stay the same: slopes from −5% to +8%, and at most 800 W in ERG.

## 2026-12-30: Viro 0.3.0

### Riding

- **Keep riding without getting off the bike.** When a ride pauses by itself, because you stopped pedalling, the signal dropped or Viro was hidden, just pedal and it carries on from a light load. A pause you choose yourself still waits for you, and **Ride settings** can switch carrying on by pedalling off. Slow legs in the first 10 seconds after a start or a pause no longer pause the ride again, which used to trap riders in a loop of pausing and resuming.
- **A trainer that drops out comes back by itself.** Viro keeps calling it for up to 10 minutes, eases the resistance as soon as it answers, and then waits for you to pedal. You no longer have to pair it again in the middle of a ride. The pause screen says what is going on and when to stop pedalling. A heart-rate strap and handlebars come back too, without a pause.
- **Every button on Zwift Ride handlebars now has a job:** pause and carry on, ERG, target up and down, next step, view, panels, cues and finish. Finishing and skipping need a second press. A new **Controls** screen (under **Devices**, or **?** in a ride) lists every button, key and phone control, and lights up the button you press. The same list is in the [README](README.md#controls).
- **New keys:** **,** and **.** for the target, **N** for the next step, **M** for cues, **Q** to finish and **?** for the list. The up and down arrows shift too.
- **Choose and start your ride on the phone.** Before a ride the phone remote shows your workouts, the courses and the trainer modes, and has a **Start ride** button. After a ride it shows the result, and you can start the next one from the bike. After opening Viro, you connect the trainer once on the rider screen.
- **The phone remote can do everything a ride needs.** It now resumes, goes to the next step, hides the panels, switches the cues and finishes the ride, as well as pausing, shifting, ERG and the view. It also says why a ride is paused, or why one did not start.
- **Find your FTP with a ramp test.** The new **Ramp test** in the workout library raises the power every minute until you cannot hold it, then takes the load off and cools you down. One click puts the result into **Ride settings**, so that every library workout fits you.
- **The climbs no longer end in a jump.** At the top of Buchenegg and the Furka Pass you now turn round and ride back down, where Viro used to put you back at the start. The map in Strava and Garmin follows the road back too, without a straight line across it. Imported routes that do not return to their start work the same way, and at the end of a lap on the Zürich lakefront you turn round instead of flipping over.
- **Rest your legs on a descent.** On a free ride, rolling downhill without pedalling no longer pauses the ride.
- **Ride against your best ride.** On a course you have ridden before, your best ride comes along as a pale ghost, with a blue mark above its head when it is further away and on the road profile and the map. The panel still says how far you are ahead or behind, now to the metre. Your best ride is the quickest over the whole course. Until now a short sprint could count as the best.
- **Watts per kilogram** next to your power, from the weight in **Ride settings**.
- **Between two rides**, **Reconnect trainer** on the home screen calls the trainer you used last, without the browser’s list of devices. A heart-rate strap or handlebars that went to sleep come back when the next ride starts.
- You can raise the target above a coach’s power ceiling by hand. The ceiling limits the coach’s plan, not you.
- Your power, cadence and heart rate stay live while a ride is paused, so you can see that the trainer hears you.
- The camera stays out of buildings. In the drone view it no longer flies through a footbridge on the Zürich lakefront, and in the front view no longer into a house on Buchenegg. It comes closer to you there and goes back afterwards.
- The ride panel fits every screen. It no longer runs off the side of wide ones, the step keeps its name on long rides, and on phones the buttons stay round, on the panel and within reach in the map view too. Messages appear above it, so “Press again” no longer hides the button you should press.

### After the ride

- After a ride, Viro asks only for your effort and a short note. The back pain field is gone, and the coach report no longer lists it.

### On the Mac

- The bicycle menu-bar app has the Viro icon again, instead of a blank one. Build it again with `macos/build.sh` to get it.

### What Viro sends to the trainer

- After a dropout under load, Viro takes control, sends a level road and the standard pause command, and counts the trainer as back only when it confirms. A trainer that was not loaded gets no command at all, and neither does a first pairing.
- In ERG, slow legs in the first 10 seconds bring the target back to the light load of 65 W instead of pausing the ride.
- In a ramp test, the ERG target goes up by 6% of your FTP every minute. When your legs give up, it drops to 65 W at once and climbs to the cool-down as you spin again.
- On the way back from a climb in **Terrain**, the trainer gets the slope of the descent, at half strength like every descent.
- When you leave the page, Viro now waits for the release before it drops the connection.
- The limits are the same as before: slopes from −5% to +8%, and at most 800 W in ERG.

All of this has been tested against a simulated trainer, heart-rate strap and handlebars, not yet on a real bike.

## 2026-12-23: Viro 0.2.0

### The Viro app

- **Rides open again.** In 0.1.0, starting a ride or a preview could fail with an error and return to the home screen.
- **The phone remote works in the app.** Choose **Phone remote** on the home screen and scan the code with a phone on the same Wi-Fi. It needs no server, account or install. See [Phone remote](docs/phone-remote.md).
- `ios/install.sh` puts Viro on your own iPhone or iPad from a Mac with Xcode, with a free Apple Account. The app then runs for 7 days. See [ios/README.md](ios/README.md#install-on-your-own-iphone-or-ipad).

## 2026-12-20: Viro 0.1.0, the first app

### The Viro app

- **A Mac app you can download.** Viro now comes as an app that rides on its own: no Chrome, no Terminal, no server. Download it from the [releases page](https://github.com/Quentin-Gigon/viro/releases/latest). The same app builds for iPhone and iPad and will come to TestFlight and the App Store.
- The app holds the courses, workouts, gears, ERG, ride history and file exports, and saves rides on the device. The phone remote, sessions from a coach and Send to Strava still need Viro’s server, so the app hides them.
- The app can still show your own Viro server: **Command-comma** (or a two-finger double-tap) → **Use my own server…**. **Ride on this device** goes back.
- In the app, **Licences and credits**, **Course sources** and the map credits now open when tapped.

### After the ride

- **Send to Strava** shows why Strava refused a ride, in Strava’s own words, and offers the next step: connect again, try again, or upload the FIT by hand. Refusals are also written to the server log, without keys or ride data.
- A ride Strava already has counts as sent. Saved rides can be sent or retried from **History**.
- **Ride settings** shows the connected Strava account, with **Connect again** and **Disconnect Strava** (which revokes Viro’s access at Strava).
- Viro now also asks Strava for the optional “View data about your private activities” permission, so uploads can be marked as a Virtual Ride when activities are private by default. Only “Upload your activities” is required.
- **Send to Strava** no longer flags a ride on a surveyed course (Zürich, Buchenegg, the Furka Pass) as a trainer ride, so Strava shows it as a Virtual Ride with its map and elevation. Rides without course positions, such as Aurora Valley, keep the trainer flag.

## 2026-12-19: first public build

The first build published as its own project, based on the Zürich integration build.

### Riding

- A visible rider on a road bike, with legs that follow your real cadence, and five camera views: behind, rider’s eyes, side, front and drone. **C** or **1** to **5** change the view, and so do the camera button, the phone remote and the Y button on Zwift Ride bars.
- Experimental Zwift-style virtual shifting: 24 virtual gears on trainers that answer on Zwift’s Bluetooth service (Zwift Hub, KICKR CORE with Zwift Cog). Tested only against a simulated trainer so far. Other trainers keep 18 simulated gears, and Viro falls back to them without pausing.
- Swiss courses on surveyed terrain, with mapped buildings and trees: Zürich Lakefront, Buchenegg and the Furka Pass, plus the fictional Aurora Valley.
- Workouts library, block editor, ZWO import and export, ERG, Terrain, Flat road and Sensors only modes, GPX route import.
- Switch ERG on or off during any ride with the ERG button, the **E** key or the phone remote. In a ride without targets, ERG holds your recent power (at least 100 W), adjustable in 5 W steps. Not available in Sensors only mode.
- The coach suggests, the rider decides: a coach’s session never blocks, locks or limits a ride. Start is always available, every mode, both gear systems and the ERG switch work on coach-limited days, and the coach’s power ceiling and heart-rate limit are alerts only. Rest, pending, other-sport and already-logged days show as suggestions.
- Phone remote for shifting, pausing, switching ERG and changing the view.

### After the ride

- FIT export as a virtual cycling activity, so Strava files it as a Virtual Ride. TCX stays as a second format.
- The Swiss courses’ map positions are included in ride files by default, so Strava and Garmin draw the route. A ride setting turns this off.
- **Delete ride** on the ride summary and in History. It also removes the ride from the coach’s history.
- Optional **Send to Strava** from the local server, with your own Strava API app.

### Project

- New README for riders, a developer guide and docs for the phone remote and Strava.
- Contributing guide, issue forms and a pull request template.
- The original Golden Hour Ride app (its page, sounds, textures, phone relay, deploy script and trailer tooling) is no longer in the tree. Viro never loaded it. It stays in the git history and upstream.
- **Start Viro** explains what to do when Python is missing and suggests Chrome or Edge.
