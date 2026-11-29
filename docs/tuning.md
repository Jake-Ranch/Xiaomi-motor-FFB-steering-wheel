# Tuning guide

The goal is a rim that is **heavy enough to feel, stable enough not to fight you, and safe enough not
to hurt you**. There are only four parameters that matter for that, and they interact.

- [The four knobs](#the-four-knobs)
- [A safe tuning path](#a-safe-tuning-path)
- [Diagnosing feel problems](#diagnosing-feel-problems)
- [Dead zone and centre buzz](#dead-zone-and-centre-buzz)
- [Vibration tuning](#vibration-tuning)
- [Direction and target angle](#direction-and-target-angle)
- [Saving what you tuned](#saving-what-you-tuned)
- [Anti-patterns](#anti-patterns)

## The four knobs

| Knob | Unit | What it really controls | Start |
|---|---|---|---|
| `MAX_CURRENT` | A | **How hard the rim can ever push.** Your safety limit and the ceiling on every other setting | 3.0 |
| `K_SPRING` | A/° | How heavy the rim feels per degree of error | 0.010 |
| `K_DAMPER` | A/(°/s) | How quickly motion is resisted — kills oscillation | 0.0010 |
| `DEAD_ZONE_DEG` | ° | How much play there is around centre | 1.0 |

The relationship that trips people up: **`K_SPRING` is meaningless without `MAX_CURRENT`.** A spring
stiffness that would command 2 A at 30° does nothing if `MAX_CURRENT` is 1 A — you just get a hard
stop. Always raise them together.

The second relationship: **damping scales with the square root of spring.** If you multiply
`K_SPRING` by 5, multiply `K_DAMPER` by about 2.24 (`√5`) to keep the same stability margin.

## A safe tuning path

1. **Bench first, game second.** Rim off the rig, `USE_MODE = 1`, `MAX_CURRENT = 3 A`.
2. **Verify self-centring.** Turn 30° and release. It should return smoothly, overshoot once at most.
3. **Raise the spring in steps** and raise `MAX_CURRENT` with it. A useful ladder:

   | Feel | `K_SPRING` | `MAX_CURRENT` |
   |---|---:|---:|
   | Light, arcade | 0.030 | 4 A |
   | Medium (recommended start) | 0.050 | 5 A |
   | Heavy, road-car | 0.080 | 8 A |
   | Very heavy, truck/plant | 0.120+ | 12 A+ |

4. **If it oscillates**, do not immediately add damping everywhere — add `K_DAMPER` first, then
   consider reducing `K_SPRING` by 20 %.
5. **Only then** touch `DEAD_ZONE_DEG`, `EMA_ALPHA`, `FRICTION_COMP`, `K_INT`.
6. **Finally** the force curve, which overrides the spring entirely.

Change one value, drive one lap, decide. Two changes at once teach you nothing.

## Diagnosing feel problems

| What you feel | Likely cause | Fix |
|---|---|---|
| Rim oscillates left-right after a fast input | Too little damping for the spring strength | ↑ `K_DAMPER` (×1.5 steps), or ↓ `K_SPRING` 20 % |
| Rim feels like it is in treacle, slow to follow | Too much damping, or heavy filtering | ↓ `K_DAMPER`, ↑ `EMA_ALPHA` toward 1.0 |
| Rim is notchy/sticky at low speed | Static friction dominating | ↑ `FRICTION_COMP` a little (0.05–0.2) |
| Rim drifts away from centre under constant load | No integral action | ↑ `K_INT` (0.005–0.02) with `INT_LIMIT` unchanged |
| Rim buzzes when you let go at centre | Spring fighting a dead zone that is too small | ↑ `DEAD_ZONE_DEG`, or ↓ `FRICTION_COMP` |
| Rim "clicks" at high speed | Current updates lagging the loop | ↑ `EMA_ALPHA`, check `PC_SEND_INTERVAL_MS` |
| Rim goes limp when you hit a lock | Motor protection tripped (bus over-voltage / over-current) | `<SERVICE>`, add supply headroom, keep `MOTOR_CURRENT_LIMIT` ≥ `MAX_CURRENT` |
| Wheel pushes the same way you steer | Sign convention | `DIR_SIGN = -1` (or `angle_invert` for the stick) |
| Force curve has no effect | A different curve is active, or values exceed the clamp | Send `<FCURVE,>` to clear, raise `MAX_CURRENT` |

## Dead zone and centre buzz

The dead zone suppresses **only** the spring term. Damping still acts inside it. That design gives
you:

- no static buzz at centre (no force is commanded there at all),
- no undamped sweep through centre (damping still works).

There is a linear ramp from the dead zone edge to 1.5× the dead zone, so the transition is not a step.
If you can still feel a "notch" at the edge, raise the dead zone slightly rather than smoothing the
ramp — the ramp exists to avoid exactly the opposite problem (a rubbery band).

`FRICTION_COMP` is the other buzz source: it adds a constant force in the direction of the commanded
torque, which at centre can flip-flop every cycle. Keep it at 0 unless you genuinely have stiction.

## Vibration tuning

Two modes:

| `VIB_MODE` | Formula (per side) | Character |
|---|---|---|
| `kick` (default) | `VIB_FORCE × (max(l,r) − VIB_THRESHOLD) / (1 − VIB_THRESHOLD)` | Sharp impulse, like hitting a kerb |
| `offset` | `(l − r) × VIB_GAIN`, clamped to ±`VIB_MAX` | Proportional push, like road texture |

Tuning notes:

- `VIB_FORCE` is in amps and is **still clamped by `MAX_CURRENT`**. If the wheel is already at the
  clamp from the spring, rumble adds nothing — you cannot feel it until you release the load.
- `VIB_THRESHOLD = 0.05` filters controller drift. Too high and light rumble disappears; too low and
  an imperfect pad vibrates on its own.
- `VIB_RAMP_MS` softens the kick (0 = sharpest).
- `VIB_TIMEOUT_MS = 200` is a safety net: if the host stops sending, the vibration stops. Do not raise
  it casually — it is the difference between "the game crashed" and "the wheel is now a paint shaker".

## Direction and target angle

- `DIR_SIGN = ±1` fixes the direction of the **motor's** force.
- `angle_invert` (PC-side) fixes the direction of the **virtual stick**.
- These are independent: a wheel can be mechanically correct and still map to an inverted stick.

`TARGET_ANGLE_DEG` is where the spring pulls to. `0` means self-centre. A non-zero value lets a game
(or a script) command an absolute angle with `<T,deg>` — the hook for real game force feedback, not
just rumble. `PC_TARGET_TIMEOUT_MS` can be set so the wheel returns to 0 if the PC goes quiet.

## Saving what you tuned

Three layers, in increasing permanence:

1. **RAM** — slider moves take effect immediately.
2. **`wheel_cfg.txt` on the board** — anything sent via `<CFG,…>` is merged in and survives power
   cycles. This is the normal end state.
3. **`pinconfig.py`** — becomes the new factory default. Use **📋 生成 pinconfig.py 片段** in the GUI,
   paste the generated block into section 4–6 of the file, upload, done.

If you want to go back to step 3's values without reflashing: **🗑 清除ESP32固化** (sends `<RESET>`),
then reset the board.

Keep a profile per mood: **💾 另存配置** writes `steering_profile.json`; the GUI's **📂 载入配置**
restores it. Because it is plain JSON, profiles belong in git.

## Anti-patterns

| Don't | Why |
|---|---|
| Raise `K_SPRING` without `MAX_CURRENT` | The spring saturates at the clamp and feels like a hard stop |
| Lower `MAX_CURRENT` to stop oscillation | It hides the symptom and makes the rim mushy |
| Tune `K_INT` before the spring is stable | You will chase a moving target |
| Set `FRICTION_COMP` to a big value to "make it feel connected" | Centre buzz and heat |
| Add a force curve before the spring feels right | The curve replaces the spring — tune them separately |
| Set `MAX_CURRENT` above `MOTOR_CURRENT_LIMIT` | The motor clamp wins anyway; the extra headroom is an illusion |
| Leave `USE_MODE = 0` and wonder why nothing moves | That switch deliberately disables torque output |
| Test with a game directly after a change | The game adds its own force model on top of yours |
