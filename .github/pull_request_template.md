## What this changes

<!-- A short description, in plain words. Link the issue it fixes, for example "Fixes #12". -->

## How I tested it

- [ ] `python3 -m unittest discover -s tests`
- [ ] `node --test tests/*.test.mjs ios/Tests/Bridge.test.mjs`
- [ ] `python3 tools/build_swiss_routes.py --check` and `python3 tools/stamp_cache.py --check`
- [ ] Browser tests (`tests/browser_smoke.py`, `tests/scenery_smoke.py`), if the app changed
- [ ] Rode it on a real trainer: <!-- which trainer, computer and browser -->
- [ ] Only tested with Preview or the simulated trainer

## Checklist

- [ ] If this touches trainer control, ERG, gears or pause and release, I explained what changed and how I tested it.
- [ ] I updated the README or `docs/` if riders will notice the change, and added a line to `CHANGELOG.md` under **Unreleased**.
- [ ] No ride files, private settings, tokens or personal paths are included.
