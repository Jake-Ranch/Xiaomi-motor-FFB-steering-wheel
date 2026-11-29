# Contributing

Thanks for taking the time to improve this project. It is a single-builder hobby project that got
published, so the most valuable contributions are **reports from other builds** and **the boring
polish** (docs, translations, presets).

## Ways to contribute

| Kind | Examples |
|---|---|
| 🐛 Bug reports | "Pedal 2 reads 65535 on an ESP32-WROVER", with logs |
| 🧰 Build reports | Your motor, gearing, rim mass, and the tuning values that worked |
| 📝 Documentation | Fix an unclear step, add a wiring photo, correct a value |
| 🌍 Translation | English UI strings for `host/config_gui.py` and the firmware logs |
| 🎛️ Presets | A `steering_profile.json` + `force_curve.json` pair per motor variant |
| ⚙️ Code | Features, refactors, tests |

## Before you open a PR

1. **Open an issue first** for anything non-trivial. It is much cheaper to agree on the approach in
   two comments than to review a 600-line rewrite.
2. **Read the memory budget** in [`docs/architecture.md`](docs/architecture.md#the-memory-budget) if you
   touch `firmware/`. New firmware features have to be paid for:
   - move logic to the PC, or
   - keep the statement count flat, or
   - justify why the extra 5 KB will not cause `MemoryError` on a board that boots with ~44 KB free.
3. **Keep the protocol honest.** If you change the telemetry frame, bump
   `uart_link.FRAME_API` and update *all* parsers (`host/gamepad_mapper.py`,
   `host/config_gui.py`, `host/serial_monitor.py`) in the same commit.
4. **Test what you can.** You do not need hardware to run the checks in CI:
   ```bash
   python -m py_compile firmware/*.py host/*.py
   python host/serial_monitor.py --help
   ```
   Say clearly in the PR what you tested on real hardware and what you did not.

## Style

- Python: 4 spaces, no tabs, lines ≤ 100 columns where practical. The existing code is deliberately
  comment-heavy in Chinese — keep comments that explain *why*, drop ones that restate *what*.
- Firmware comments and host comments may be Chinese or English; English is preferred for anything
  user-visible in a new file.
- Do not reformat whole files in a feature PR. Separate commits, please.
- Do not add a dependency to `host/requirements.txt` without a short note in the PR explaining why the
  standard library is not enough.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/) are appreciated:

```
feat(firmware): add CAN node-id autodetect
fix(host): stop sending rumble after disconnect
docs(protocol): document FRAME_API 4
```

## What not to send

- **Vendor material.** Do not add the motor's PDF manual, MicroPython builds, driver installers or any
  other file whose licence you cannot grant. Link to it instead.
- **Personal data.** Strip usernames, absolute paths, Wi-Fi credentials and serial numbers from logs
  and screenshots.
- **Secrets.** No API keys or tokens in code, configs, logs or issues.
- **Generated artefacts.** `dist/`, `build/`, `__pycache__/`, `*.spec`, `*.exe` are ignored on purpose.

## Licensing of contributions

By submitting a pull request you agree that:

- code contributions are licensed under **MIT**,
- changes to `hardware/` are licensed under **CERN-OHL-W-2.0**,
- documentation and image contributions are licensed under **CC BY 4.0**,

matching the repository's existing split (see [Licensing](README.md#licensing)).

## Reporting security issues

Do not open a public issue. See [`SECURITY.md`](SECURITY.md).

## Code of conduct

Participation is covered by [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md). Be decent; that is the whole
policy.
