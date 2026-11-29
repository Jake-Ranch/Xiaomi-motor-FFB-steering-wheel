# Calibration

Three things get calibrated: the **wheel's zero point**, the **pedals**, and (optionally) the
**force curve**. Do them in this order — the rest of the tuning assumes they are correct.

- [1. Wheel zero (mechanical centre)](#1-wheel-zero-mechanical-centre)
- [2. Pedals](#2-pedals)
- [3. Force curve](#3-force-curve)
- [Verification checklist](#verification-checklist)
- [Common calibration mistakes](#common-calibration-mistakes)

## 1. Wheel zero (mechanical centre)

The motor reports an absolute position in radians; the firmware needs to know which position
corresponds to "straight ahead".

**Automatic (default).** On every boot the firmware:

1. turns the status LED on,
2. takes `ZERO_SAMPLE_N = 20` readings,
3. averages them into the zero reference,
4. prints `zero=... rad` on the REPL.

During that second: **centre the rim by hand and do not touch it.** If you hold it off-centre, that
becomes "straight ahead" and the wheel will fight you all session.

**Permanent.** Copy the printed value into `pinconfig.py`:

```python
ZERO_RAD_MANUAL = -0.0123      # whatever the log printed
```

Upload that one file and reset. You no longer need to hold the rim at boot — useful when the wheel is
bolted to a rig.

> Sign conventions: if the reported angle increases when you steer *right*, that is the natural
> direction. If the wheel pushes the same way you steer, you want `DIR_SIGN = -1`, not a re-zero.

## 2. Pedals

The ESP32 sends **raw** ADC values (`0–65535`); the PC decides what "released" and "fully pressed"
mean. Calibration therefore lives in `host/btn_map.txt` and needs no reflash.

### Wizard (30 seconds)

1. In the GUI, press **🎯 踏板标定**.
2. **Feet off both pedals.** Click **开始采集** (start capture). The wizard collects ~100 raw samples.
3. **Press both pedals fully.** Click **开始采集** again. Another ~100 samples.
4. Click **保存** (save).

The wizard trims the top and bottom 10 % of each sample set to reject outliers, then writes:

```ini
PEDAL_OIL_MIN_RAW   = 13470
PEDAL_OIL_MAX_RAW   = 47932
PEDAL_BRAKE_MIN_RAW = 14217
PEDAL_BRAKE_MAX_RAW = 45576
PEDAL_OIL_INVERT    = 0
PEDAL_BRAKE_INVERT  = 0
```

(Those numbers are one machine's — yours will differ.)

### Normalisation, including the noise margins

The mapper does this for every frame:

```text
if INVERT: raw = MIN + MAX - raw          # pedals that rest at the high end
x = (raw - MIN) / (MAX - MIN)

x <= -0.10  -> 0        # i.e. raw <= MIN * 1.1 on the low side
x >=  0.90  -> 1        # i.e. raw >= MAX * 0.9 on the high side
else        -> x clamped to [0, 1]
```

The 10 % end-stop margins matter:

- **Bottom:** ADC noise around `MIN` never produces a phantom brake input.
- **Top:** noise never prevents reaching 100 % throttle.

They also mean the last 10 % of physical travel is treated as "fully pressed" — intentional, and the
reason a freshly calibrated pedal may show `1.0` slightly before the mechanical stop.

### If the pedal reads backwards

Rest position high, pressed position low → set the matching `PEDAL_*_INVERT = 1` (the wizard does
this automatically if it notices MIN > MAX). Do not swap the wiring to fix it.

### If a pedal is dead or pinned

| Reading | Likely cause |
|---|---|
| Always `0` | Wiper not connected, supply missing, or calibration not run at all (an uncalibrated pedal reports 0) |
| Always `65535` | Wiper shorted to 3V3, or `INVERT` set on a pedal that does not need it |
| Slow sawtooth 0 → max → 0 over seconds | Floating input: cold joint on the signal wire. This is a real failure mode, not noise — re-solder |
| Jitter of ±2000 counts | Long unshielded wire; add the 100 nF cap, twist the signal with GND, move away from motor cables |

The firmware reads each channel twice and discards the first conversion, because the ESP32 SAR ADC
returns a ghost value right after switching channels. Two pedals are read 200 µs apart for the same
reason — do not "optimise" that away.

## 3. Force curve

The force curve replaces the linear spring with `torque = f(|error|)`, which is how you get a rim
that is light near centre and very heavy at the locks.

1. Set `angle_max` (steering slider) to your real usable range, e.g. 45° or 110°.
2. Drag points on the blue canvas. The x axis is degrees of error, the y axis is amps of commanded
   current.
3. Watch out for `MAX_CURRENT`: it clamps *after* the curve, so a point above the clamp is flattened.
   Want 10 A at 45°? Raise `MAX_CURRENT` to 12 first.
4. Send with **📤 立即下发** (or enable auto-apply). The GUI also re-sends the curve every time it
   connects, because the board does not persist it.

Rules enforced by the firmware on `<FCURVE,…>`:

- Up to 12 points.
- Angles non-decreasing and ≥ 0; forces ≥ 0.
- `<FCURVE,>` (empty) clears the curve and restores the linear spring.
- Beyond the last point the last segment's slope is extrapolated — that is your end-stop.

While a curve is active, `K_SPRING`, `K_INT` and `FRICTION_COMP` have no effect. Damping
(`K_DAMPER`) still applies, and `MAX_CURRENT` still clamps.

## Verification checklist

Before you hand the wheel to a game:

- [ ] Rim returns to centre by itself, with no visible oscillation.
- [ ] Pressing a pedal shows a smoothly rising bar from 0 to 1 and back.
- [ ] Every physical button shows up in the telemetry button list, one at a time.
- [ ] The verify row in the GUI is green for the parameters you care about.
- [ ] 📳 测试震动 produces a short, strong kick that stops by itself.
- [ ] Killing the host app (or pulling the USB cable) stops the vibration within ~200 ms.
- [ ] Angle increases to the right when you steer right (or `DIR_SIGN` is flipped).
- [ ] `MAX_CURRENT` is at a value you are comfortable with a child (or a guest) grabbing the rim.

## Common calibration mistakes

| Mistake | Result |
|---|---|
| Zeroing while holding the rim | Wheel permanently pulls to one side |
| Calibrating pedals with a foot resting on them | First 10 % of travel does nothing |
| Copying someone else's `PEDAL_*` values | Wrong or inverted pedals |
| Editing `foot_min` / `foot_max` to "fix" pedals | Nothing happens — those keys are deprecated |
| Lowering `MAX_CURRENT` to fix oscillation | Makes it mushy; the real fix is more `K_DAMPER` or less `K_SPRING` |
| Testing the force curve without raising `MAX_CURRENT` | The curve looks right on the canvas, feels flat on the rim |
