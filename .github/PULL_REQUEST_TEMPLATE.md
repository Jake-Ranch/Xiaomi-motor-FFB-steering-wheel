## What changed

<!-- One paragraph. Link the issue if there is one: Fixes #123 -->

## Type

- [ ] Bug fix
- [ ] New feature
- [ ] Documentation
- [ ] Translation
- [ ] Tuning preset
- [ ] Refactor / cleanup

## How it was tested

- [ ] `python scripts/check_repo.py` passes
- [ ] Host app started and connected to a real board
- [ ] Firmware uploaded and boots without `MemoryError`
- [ ] Pedals / buttons / rumble verified on hardware
- [ ] Not tested on hardware (explain why below)

<!-- Describe the setup you tested with: board, motor, host OS, Python version. -->

## Firmware checklist (only if `firmware/` changed)

- [ ] Boot-path statement count did not grow without justification
- [ ] Tested on a board with the normal file set (no leftover `pedal_*.py`)
- [ ] If the telemetry frame changed: `uart_link.FRAME_API` bumped **and** every host parser updated
- [ ] If a new `pinconfig.py` key was added: default value added to `main.py` `_DEFAULTS` too

## Licensing

- [ ] Code changes are MIT-compatible
- [ ] `hardware/` changes are CERN-OHL-W-2.0-compatible
- [ ] Documentation changes are CC BY 4.0-compatible
- [ ] No third-party material was added without a licence note in `THIRD_PARTY_NOTICES.md`
- [ ] No secrets, personal paths or personal data in the diff

## Screenshots / logs

<!-- Before/after, REPL output, GUI screenshots. Redact anything personal. -->
