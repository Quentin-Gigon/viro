# Indoor cycling projects worth studying

GitHub snapshot from 13 December 2026. I searched for Zwift alternatives, virtual cycling, indoor cycling, smart trainers and FTMS, then checked repository metadata and project documentation. These are selected relevant results. Stars measure attention, and a popular companion can still require an existing commercial app. Counts and licences may change.

## Where to start

**[Auuki](https://github.com/dvmarinoff/Auuki)** is the closest independent option for a browser workout on a Bluetooth trainer. **[GoldenCheetah](https://github.com/GoldenCheetah/GoldenCheetah)** is a good choice for inspecting long-term training data. **[Golden Hour Ride](https://github.com/jamiemarsland/golden-hour-ride)** provides a small, permissively licensed starting point for a scenic ride. It is the basis of this fork. Sihl has its own studio, courses, simulation, training and export code. The handlebar integration adapts the upstream MIT implementation.

### Standalone rides, workouts and analysis

| Project | Stars | Licence | Useful idea |
| --- | ---: | --- | --- |
| [GoldenCheetah](https://github.com/GoldenCheetah/GoldenCheetah) | 2,277 | GPL-3.0 | Desktop analysis, indoor training and sensor support |
| [Auuki](https://github.com/dvmarinoff/Auuki) | 938 | AGPL-3.0 | Browser pairing, structured training, ERG, grades, ZWO and FIT |
| [Dundring](https://github.com/dundring/trainer) | 90 | Apache-2.0 | A straightforward workout editor, Bluetooth control and shared sessions |
| [Wanderlap](https://github.com/AyushPandey218/Wanderlap) | 71 | MIT | Real road discovery and 3D navigation on Android |
| [Bfree](https://github.com/bfree-trainer/bfree) | 64 | GPL-3.0 | Privacy, local data and browser control |
| [Golden Hour Ride](https://github.com/jamiemarsland/golden-hour-ride) | 48 | MIT | Scenic Three.js riding and optional button control |
| [OpenRadlr](https://github.com/Lethonium/OpenRadlr) | 32 | AGPL-3.0 | Riding with friends and computer riders |
| [VeloPopuli](https://github.com/pepperstm/velopopuli) | 23 | GPL-3.0 | GPX scenery, recorded efforts and timed climbs |
| [Wattroom](https://github.com/natrontech/wattroom) | 16 | AGPL-3.0 | Group workouts and shared progress |

### Companion tools and coaching

| Project | Stars | Licence | How it fits |
| --- | ---: | --- | --- |
| [zwift-offline](https://github.com/zoffline/zwift-offline) | 1,466 | AGPL-3.0 | Partial server implementation requiring the Zwift client. The project README marks this repository deprecated. |
| [QZ](https://github.com/cagnulein/qdomyos-zwift) | 942 | GPL-3.0 | Connect otherwise unsupported gym equipment to training apps |
| [netbrain/zwift](https://github.com/netbrain/zwift) | 725 | Unlicense | Run the existing Zwift client on Linux |
| [BikeControl](https://github.com/OpenBikeControl/bikecontrol) | 680 | [Non-commercial terms](https://github.com/OpenBikeControl/bikecontrol/blob/main/LICENSE) | Optional controller mappings. The current licence restricts commercial use. |
| [Gymnasticon](https://github.com/ptx2/gymnasticon) | 329 | MIT | Reuse compatible older exercise bikes |
| [SmartSpin2k](https://github.com/doudar/SmartSpin2k) | 293 | GPL-2.0 | Add a hardware actuator to spin bikes |
| [Claude Coach](https://github.com/felixrieseberg/claude-coach) | 257 | MIT | Multisport intake, calendar, workout formats and training plans |
| [FortiusANT](https://github.com/WouterJD/FortiusANT) | 169 | GPL-3.0 | Bridge legacy Tacx trainers |
| [KickrShiftr](https://github.com/jvivenot/KickrShiftr) | 31 | MIT | Historical wheel-size approach. Sihl keeps the trainer’s wheel configuration unchanged. |

[Zimmerberg](https://zimmerberg.stoppels.ch/) is a useful example of a Zürich-focused ride. I could not verify an open-source repository and reuse licence for that site. Its code and assets are excluded. The listed GPL, AGPL and non-commercial projects informed the comparison. Their code is not bundled.

## What Zwift Coach does

[Zwift’s product page](https://www.zwift.com/uk/zwift-plus) and [Coach guide](https://support.zwift.com/en_us/using-zwift-coach-H1dGtRxTGe) describe an adaptive cycling coach in Zwift Plus, set up in Companion. Riders choose a goal, experience and availability. Plans can span 4, 8 or 12 weeks, or target an event up to six months ahead. It uses up to 90 days of available history, can suggest changes and considers the training benefit of substituted workouts.

[Zwift’s connected-data guide](https://support.zwift.com/en_us/zwift-coach-and-connected-data-HJ3KoAe6fg) lists completed activities from Garmin, Hammerhead and Wahoo, plus Oura or WHOOP scores for day-of guidance. Planned workouts from third-party services can appear alongside a Coach recommendation because Coach excludes them from its schedule.

Sihl uses one multisport coach as the source of the dated ride. The coach reviews recent training across sports, recovery, availability and rider feedback, then sends the prescription explicitly. A pending session awaits morning review. Editing the plan, approving it, or replacing it with rest updates the same date. At launch Sihl loads the latest decision and checks again before starting. It never guesses an FTP increase or turns an old prescription into today’s ride. The app itself calls no AI service.

## Hardware takeaways

- Wahoo added Bluetooth FTMS to the original CORE in [firmware 1.1.1](https://support.wahoofitness.com/hc/en-us/articles/360000217839-KICKR-CORE-Firmware-Release-Notes). Check the specific model and firmware in the Wahoo app, then close that app before pairing.
- Wahoo documents [native virtual shifting](https://support.wahoofitness.com/hc/en-us/articles/16865097915666-Virtual-shifting-with-Wahoo-smart-trainers) for specific apps, firmware and controllers. Sihl uses its own resistance steps through FTMS simulation and ±5 W adjustments in ERG. The displayed gear is an app setting. It does not reproduce Wahoo’s native 24 ratios.
- For the first test, use flat road at easy effort. Check actual power, cadence, a single easier shift, pause and release before trusting automated resistance. A firmware-specific refusal can leave only measured sensors available. Always stop pedalling if resistance feels wrong.
