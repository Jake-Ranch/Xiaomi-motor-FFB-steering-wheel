# Security policy

This is a hobby hardware project, but it does talk to a kernel driver and it does drive a motor, so
security reports are welcome and taken seriously.

## What counts as a security issue

**In scope**

- A way for a malicious serial frame to crash the firmware into an unsafe state (motor stuck at full
  torque, watchdog disabled, safety clamp bypassed).
- Code execution or file-system access on the host from data received over the serial port.
- Path traversal / arbitrary write in the host app's config or profile handling.
- A leaked credential or personal identifier anywhere in the repository history.

**Out of scope**

- Physical risk from normal operation (that is covered by the safety notes in the README; a 30 N·m
  motor is dangerous by design).
- Vulnerabilities in third-party dependencies — please report those upstream:
  [vgamepad](https://github.com/yannbouteiller/vgamepad),
  [ViGEmBus](https://github.com/nefarius/ViGEmBus),
  [pyserial](https://github.com/pyserial/pyserial),
  [MicroPython](https://github.com/micropython/micropython).
- Anything that requires an attacker to already have physical access to the board or the PC.

## How to report

1. **Do not open a public issue.**
2. Use GitHub's **private vulnerability reporting**: repository → *Security* → *Report a
   vulnerability*.
3. Include: affected file/version, a reproduction (a frame sequence or a config file is ideal), the
   impact you believe it has, and whether you want credit in the fix.

You can expect an initial response within about a week — this is maintained by volunteers, not a
company. If a fix is warranted, it will be released together with a short advisory and a changelog
entry.

## Supported versions

The repository tracks a single rolling release. Only the **latest commit on `main`** receives fixes;
there are no maintained branches for older versions.

## Handling of secrets

The project deliberately contains **no credentials**:

- No API keys, tokens or passwords anywhere in the source, configs or docs.
- No personal identifiers in `LICENSE`, configs or commit metadata beyond the copyright holder's
  chosen handle.
- The firmware stores **one** file on the board (`wheel_cfg.txt`) containing numeric tuning values
  only — no credentials, no network settings.
- The host app reads and writes only local files next to itself plus the serial port.

If you find a secret in the repository or its history, report it privately using the process above;
do not paste the secret into an issue.
