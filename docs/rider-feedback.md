# Sihl Ride · Lessons from indoor cycling discussions

**Start with the interrupted interval.** One KICKR CORE rider could not find a way to reconnect without ending a workout. Another [lost the trainer connection](#dropouts-and-erg-restarts) while the Zwift Ride bars and heart monitor stayed connected. The rider needs to know which device failed, when to stop pedalling and how much work is saved.

## Priorities for iPhone, Mac and web

These proposals are ordered by the consequences of failure on a KICKR CORE with Zwift Ride handlebars.

1. **[Confirm control before applying resistance.](#pairing-and-control)** Show the power source, resistance control and each Ride controller separately. Test two identically named devices, button presses under no load and a refused command. Distinguish 0 W from missing data. Wait for fresh pedalling power to start the clock.
2. **[Recover the same interval.](#dropouts-and-erg-restarts)** Drop the trainer signal while heart rate stays live. Pause, clear queued commands and tell the rider to stop pedalling if release is uncertain. Offer reconnect and partial save. Restore ERG gradually after manual resume, confirmed control and fresh power. Repeat after switching iPhone apps.
3. **[Keep the recording through a failure.](#offline-starts-and-ride-recovery)** Check host and internet access separately. Explain offline options and verify the prescription before a coached start. Force-quit and recover a checkpoint. Disconnect at finish, reconnect and retry twice. Expect one ride, clear “saved on device” and “saved on host” states, and manual FIT export.
4. **[Make each press predictable.](#shifting-and-road-feel)** Label ± as gears, ERG watts or unavailable. Show each press immediately, then indicate trainer acknowledgement or a limit. Shift up once, down twice, then pause. No stale command should replay on resume. Check step size on the CORE at steady cadence.
5. **[Make motion match effort.](#virtual-speed-and-motion)** Estimate route time at a chosen effort. Distinguish measured watts from virtual speed and road grade from requested trainer slope. Replay identical watts on flats and climbs. Scenery should follow simulated distance even with hill resistance off. Offer reduced motion.
6. **[Keep essentials within reach.](#scenery-and-ride-controls)** Freeze the scenery during a 60-second step with live power. Timing, distance, samples and cues should match a map-only run. Keep watts, target and time left readable from the saddle. Put pause within reach. Offer next grade and distance to crest. Let riders hide competitive cues on easy days.
7. **[Explain coaching decisions.](#coaching-and-recovery)** Riders questioned both a hard session retained after illness and an unexpected reduction. Show today’s purpose and reasons for changes. Review runs, swims, extra rides, effort and time off. Preserve imported cues or flag omissions. Let riders ease off or stop. Separate planned and completed work.

## Evidence and limits

I reviewed 28 public Reddit posts from nine communities on 13 December 2026. I looked for specific problems and workarounds, so the sample overrepresents difficulties. Recurring reports suggest what to test, but cannot establish prevalence, causes or current app behaviour. Preferences about feel and layout are personal.

### Pairing and control

| Posted (UTC) | Discussion | Rider report |
| --- | --- | --- |
| 2023-02-19 · r/FulGaz | [Connection Issues](https://www.reddit.com/r/FulGaz/comments/116lt0c/connection_issues/) | With two KICKRs nearby, the rider reported long waits and attempts to connect to the wrong trainer. |
| 2026-11-04 · r/trainingpeaks | [TrainingPeaks Virtual: Have You (Successfully) Edited Names for Your Sensors?](https://www.reddit.com/r/trainingpeaks/comments/1xnzdjl/trainingpeaks_virtual_have_you_successfully/) | The rider wanted local names to distinguish identical heart rate monitors. |
| 2026-06-28 · r/mywhoosh | [Wahoo KICKR CORE 2 + MyWhoosh: Connection issues, 0 watts when pedaling – anyone else?](https://www.reddit.com/r/mywhoosh/comments/1uhve5t/wahoo_kickr_core_2_mywhoosh_connection_issues_0/) | A CORE 2 appeared connected but showed 0 W while pedalling. Connecting in the Wahoo app first sometimes helped. |
| 2025-11-30 · r/wahoofitness | [New to KICKR CORE 2 and SYSTM, not sure what I am doing wrong](https://www.reddit.com/r/wahoofitness/comments/1pa5d68/new_to_kickr_core_2_and_systm_not_sure_what_i_am/) | A new SYSTM user on Mac expected automatic resistance and was unsure which level to choose with ERG off. |

### Dropouts and ERG restarts

| Posted (UTC) | Discussion | Rider report |
| --- | --- | --- |
| 2023-12-05 · r/Zwift | [How to deal with Bluetooth dropouts?](https://www.reddit.com/r/Zwift/comments/18bi7uz/how_to_deal_with_bluetooth_dropouts/) | The CORE rider wanted to reconnect without ending the workout and restarting Zwift. |
| 2025-11-07 · r/Zwift | [BLE Dropouts with Elite Justo 2 + Zwift Ride Smart Frame](https://www.reddit.com/r/Zwift/comments/1oqqrfv/ble_dropouts_with_elite_justo_2_zwift_ride_smart/) | The Elite trainer dropped while the Ride bars and heart monitor stayed connected. The rider manually re-paired the trainer to recover. |
| 2022-03-27 · r/Zwift | [What do you do to avoid spiral of death during workouts?](https://www.reddit.com/r/Zwift/comments/tp9sek/what_do_you_do_to_avoid_spiral_of_death_during/) | Struggling to restart ERG after a stop cut a 90-minute workout short at 50 minutes. |
| 2024-12-09 · r/mywhoosh | [Workout resistance going haywire](https://www.reddit.com/r/mywhoosh/comments/1haluy8/workout_resistance_going_haywire/) | A CORE rider described resistance swinging between extremes during ERG efforts. The cause was unclear. |

### Offline starts and ride recovery

| Posted (UTC) | Discussion | Rider report |
| --- | --- | --- |
| 2022-09-20 · r/Zwift | [Zwift offline?](https://www.reddit.com/r/Zwift/comments/xjb7k9/zwift_offline/) | The rider asked whether starting online would allow a workout in a shed without internet. |
| 2025-01-18 · r/Zwift | [Offline mode](https://www.reddit.com/r/Zwift/comments/1i4d2qq/offline_mode/) | Wi-Fi dropped during save. The rider could not see the workout re-upload after reconnecting. |
| 2024-11-02 · r/FulGaz | [Strava export from crashed ride?](https://www.reddit.com/r/FulGaz/comments/1ghxcnw/strava_export_from_crashed_ride/) | After a crash, FulGaz recognised the ride but Strava showed no upload. A [2024-11-03 reply](https://www.reddit.com/r/FulGaz/comments/1ghxcnw/strava_export_from_crashed_ride/lv5zcxj/) suggested retrying from History. |
| 2026-12-04 · r/wahoofitness | [Wahoo SYSTM sync to Garmin broken?](https://www.reddit.com/r/wahoofitness/comments/1ycodh7/wahoo_systm_sync_to_garmin_broken/) | Garmin authorisation appeared successful, then disappeared on reopening SYSTM on iPhone and Windows. |

### Shifting and road feel

| Posted (UTC) | Discussion | Rider report |
| --- | --- | --- |
| 2025-10-01 · r/mywhoosh | [Mywhoosh gear responsiveness](https://www.reddit.com/r/mywhoosh/comments/1nvioix/mywhoosh_gear_responsiveness/) | The rider preferred Zwift’s response. In MyWhoosh the slope sometimes changed again before a shift took effect. |
| 2026-01-22 · r/wahoofitness | [Can't ride Kickr Core because resistance is impossibly hard](https://www.reddit.com/r/wahoofitness/comments/1qjirfu/cant_ride_kickr_core_because_resistance_is/) | A CORE rider using MyWhoosh and BikeControl found adjacent gears too easy or too hard and was unsure about ERG. |
| 2026-02-23 · r/cycling | [MyWhoosh on Kicker Core 2 with Zwift Cog](https://www.reddit.com/r/cycling/comments/1rcnpk3/mywhoosh_on_kicker_core_2_with_zwift_cog/) | Speed changed on hills but the CORE 2 rider felt little resistance change. |

### Virtual speed and motion

| Posted (UTC) | Discussion | Rider report |
| --- | --- | --- |
| 2022-01-27 · r/Rouvy | [New to Rouvy - A Few Minor Suggestions](https://www.reddit.com/r/Rouvy/comments/se9tg6/new_to_rouvy_a_few_minor_suggestions/) | A rider wanted a route time estimate from watts per kilogram, quicker panel toggles and smoother displayed power. |
| 2025-10-15 · r/Rouvy | [How does Rouvy calculate speed?](https://www.reddit.com/r/Rouvy/comments/1o7deq3/how_does_rouvy_calculate_speed/) | The rider asked why the watch and Wahoo app showed 20 mph while the route sometimes showed under 12 mph. |
| 2021-02-03 · r/Rouvy | [I don't really get a sense of speed, riding feels passive](https://www.reddit.com/r/Rouvy/comments/lbkxw6/i_dont_really_get_a_sense_of_speed_riding_feels/) | To this rider, 19 and 30 mph looked much the same on screen. |

### Scenery and ride controls

| Posted (UTC) | Discussion | Rider report |
| --- | --- | --- |
| 2024-06-22 · r/FulGaz | [Frustrated with Fulgaz and all the apps](https://www.reddit.com/r/FulGaz/comments/1dm6dag/frustrated_with_fulgaz_and_all_the_apps/) | The rider liked the uncluttered video but reported unexpected interval lengths in reactive mode. A [2024-08-06 reply](https://www.reddit.com/r/FulGaz/comments/1dm6dag/frustrated_with_fulgaz_and_all_the_apps/lgrs6wm/) described using a Garmin course map with target power. |
| 2024-08-06 · r/FulGaz | [Ride lagging and not keeping up](https://www.reddit.com/r/FulGaz/comments/1el913m/ride_lagging_and_not_keeping_up/) | Video and distance froze while watts, time and speed continued updating. |
| 2025-04-24 · r/Rouvy | [Close up profile is worst that useless.](https://www.reddit.com/r/Rouvy/comments/1k6ki6l/close_up_profile_is_worst_that_useless/) | Neither the close view nor the full elevation profile answered how much climbing remained. |
| 2022-02-26 · r/Zwift | [Some thoughts on FulGaz](https://www.reddit.com/r/Zwift/comments/t26gr5/some_thoughts_on_fulgaz/) | The rider liked the next-grade cue in FulGaz and found Zwift segments tempted them above easy effort. |
| 2023-11-27 · r/FulGaz | [Follow-Up: FulGaz Issues on AppleTV (but not on MacBook)](https://www.reddit.com/r/FulGaz/comments/1854dwb/followup_fulgaz_issues_on_appletv_but_not_on/) | Switching to a MacBook improved playback for this rider but made controls harder to reach. |

### Coaching and recovery

| Posted (UTC) | Discussion | Rider report |
| --- | --- | --- |
| 2026-03-10 · r/trainerroad | [TrainerRoad used to adapt perfectly, now it barely changes anything](https://www.reddit.com/r/trainerroad/comments/1rpswmi/trainerroad_used_to_adapt_perfectly_now_it_barely/) | The rider valued reviewable changes but reported a hard session still scheduled after four sick days. |
| 2024-11-19 · r/trainerroad | [Why is TrainerRoad proposing new adaptations even if I stick to the plan? That makes no sense.](https://www.reddit.com/r/trainerroad/comments/1gvbe10/why_is_trainerroad_proposing_new_adaptations_even/) | After completing the scheduled workout, a rider questioned a proposed easier day and mentioned extra Sunday riding. |
| 2023-11-07 · r/Velo | [Balancing High-Volume Training with Work: Is TrainerRoad’s Sustained Power Build Overdoing It?](https://www.reddit.com/r/Velo/comments/17pv92q/balancing_highvolume_training_with_work_is/) | A rider found it hard to recover from a high-volume TrainerRoad plan alongside full-time work. |
| 2026-09-18 · r/trainingpeaks | [TrainingPeaks Virtual](https://www.reddit.com/r/trainingpeaks/comments/1wji7yf/trainingpeaks_virtual/) | Some comments went missing from coached TrainingPeaks sessions imported into Tacx Training, according to this Italian-language post. |
| 2024-04-13 · r/trainerroad | [Too hard workout strategy](https://www.reddit.com/r/trainerroad/comments/1c2ztgb/too_hard_workout_strategy/) | The rider weighed easing off, backpedalling and stopping early, worrying about distorted statistics. |

## Verification

Reddit returned a browser challenge. I located threads through Brave Search and the public Arctic Shift archive, then checked each title, community, ID, UTC creation date and report against the archived post and its text. Dates follow creation timestamps where search results differed. Links use archived Reddit URLs except for the Rouvy profile video and TrainerRoad illness gallery, whose indexed discussion links matched the archived community and post ID. I could not confirm later edits or live availability.

[Post metadata](https://arctic-shift.photon-reddit.com/api/posts/ids?ids=116lt0c,1xnzdjl,1uhve5t,1pa5d68,18bi7uz,1oqqrfv,tp9sek,1haluy8,xjb7k9,1i4d2qq,1ghxcnw,1ycodh7,1nvioix,1qjirfu,1rcnpk3,se9tg6,1o7deq3,lbkxw6,1dm6dag,1el913m,1k6ki6l,t26gr5,1854dwb,1rpswmi,1gvbe10,17pv92q,1wji7yf,1c2ztgb&fields=id,subreddit,title,created_utc,url) · [Cited replies](https://arctic-shift.photon-reddit.com/api/comments/ids?ids=lv5zcxj,lgrs6wm&fields=id,link_id,created_utc,body)
