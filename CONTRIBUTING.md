# Contributing to Viro

Thank you for helping. Viro is a small project, so every bug report, test ride and fix counts.

## Not a programmer?

You can still help a lot:

- **Ride it on your trainer** and [tell us how it went](https://github.com/Quentin-Gigon/viro/issues/new/choose), good or bad. Real-hardware reports are the most useful thing right now. Name the trainer, the computer and the browser.
- **Report a problem** or **suggest a feature** with the issue forms. They ask the right questions.
- **Improve the docs.** If a step in the README confused you, say where.

## Run Viro from source

You need Python 3.9 or newer. Node.js 22 or newer is only needed for the JavaScript tests.

```sh
git clone https://github.com/Quentin-Gigon/viro.git
cd viro
python3 bridge/server.py
```

Open [localhost:8791](http://localhost:8791/) in Chrome or Edge. **Preview** rides without a trainer. To keep your test rides away from your real ones, use another folder and port:

```sh
SIHL_HOME="$(mktemp -d)" python3 bridge/server.py --port 8800
```

There is no build step. Edit the files in `studio/` and reload. The [developer guide](docs/development.md) explains how the parts fit together.

## Run the tests

From the project root:

```sh
python3 -m unittest discover -s tests
node --test tests/*.test.mjs ios/Tests/Bridge.test.mjs
python3 tools/build_swiss_routes.py --check
python3 tools/stamp_cache.py --check
```

If you changed anything in `studio/`, run `python3 tools/stamp_cache.py` so the offline cache list stays up to date.

The browser tests drive real Chromium against a simulated trainer, so they need no Bluetooth equipment. Set them up once in a virtual environment (`.venv/` is ignored by git):

```sh
python3 -m venv .venv
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/browser_smoke.py
.venv/bin/python tests/scenery_smoke.py
```

## Propose a change

1. For anything bigger than a small fix, open an issue first so we can agree on the approach.
2. Fork the repository and create a branch from `main`.
3. Keep the change focused. Match the style of the surrounding code: plain ES modules and the Python standard library, no new dependencies without a good reason.
4. Add or update tests where it makes sense. Run all the tests above.
5. If you changed what a rider sees or does, update the README or the docs in `docs/`, and add a line to `CHANGELOG.md` under **Unreleased**.
6. Open a pull request and fill in the template. Say how you tested it, and whether on a real trainer or only the simulated one.

## Safety

Viro controls the resistance of real exercise equipment. Be careful with anything that changes trainer commands, ERG, gears or pause and release. Say clearly in the pull request what you changed there and how you tested it.

Never commit ride files, private settings (`private.json`), tokens or personal paths. Report security problems privately to the maintainer instead of in a public issue: use GitHub’s **Report a vulnerability** button on the Security tab.

## Licence

By contributing, you agree that your contribution is released under the project’s [MIT licence](LICENSE).
