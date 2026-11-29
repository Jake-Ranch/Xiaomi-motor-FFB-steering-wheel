# Licensing

This project is **tri-licensed**, because software, hardware designs and documentation are different
kinds of work and deserve different terms. `LICENSE` holds the MIT text that covers the code.

| Path | What it is | Licence | SPDX identifier |
|---|---|---|---|
| `firmware/`, `host/`, `scripts/` | Source code (MicroPython firmware and the Windows host app) | **MIT** — [`LICENSE`](LICENSE) | `MIT` |
| `hardware/` | Wiring diagram, bill of materials, and any mechanical design files added later | **CERN Open Hardware Licence v2 – Weakly Reciprocal** — [`LICENSES/CERN-OHL-W-2.0.txt`](LICENSES/CERN-OHL-W-2.0.txt) | `CERN-OHL-W-2.0` |
| `docs/`, `README.md`, `README.zh-CN.md`, `docs/images/` | Documentation, diagrams and original artwork | **Creative Commons Attribution 4.0 International** — [`LICENSES/CC-BY-4.0.txt`](LICENSES/CC-BY-4.0.txt) | `CC-BY-4.0` |

Third-party components keep their own licences — see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## What this means in practice

**You want to use or modify the code.** MIT: do what you like, keep the copyright notice. No warranty.

**You want to build the hardware, or sell it.** CERN-OHL-W-2.0: you may manufacture and sell, but if
you distribute a **modified hardware design**, you must publish that design under the same licence.
Using the design to build a wheel for yourself carries no obligation. This is the "weakly reciprocal"
variant: it covers the design files, not the whole product around them.

**You want to quote the docs, copy the diagrams, or translate the README.** CC BY 4.0: use freely,
including commercially, as long as you give appropriate credit, link to the licence, and indicate
whether changes were made.

**You want to contribute.** Contributions are accepted under the licence that already covers the file
you touch — code under MIT, `hardware/` under CERN-OHL-W-2.0, docs under CC BY 4.0. See
[`CONTRIBUTING.md`](CONTRIBUTING.md).

## Why not one licence for everything?

- A hardware licence grants rights over *designs* (making, selling) that software licences word
  poorly; CERN-OHL is written by and for hardware people.
- Documentation under a software licence technically requires shipping "the Software" with every
  quotation, which is silly for a README.
- MIT on the code keeps it easy to embed in other tools, which is what most visitors actually want.

If you need a single-licence answer for a corporate review, use **MIT for the code** and treat
everything else as separate works.

## Attribution

If you build this wheel, a link back is not legally required by MIT — but it is genuinely useful to
other builders, and very welcome.
