# u-boot-ci

Open CI for upstream U-Boot on Qualcomm boards. Every night it takes
U-Boot `main`, runs the checks upstream U-Boot CI runs that matter for the
Qualcomm platforms, and tests it on real boards in a LAVA lab on two
firmware stacks (each board's downstream firmware, and an open stack of
TF-A and OP-TEE), booting a pristine linux-next. The output is a public
dashboard on GitHub Pages; nothing is posted to the mailing list.

It runs nightly on upstream's default branch (`main`) and on demand for series from
the list stacked onto `main` or `master` ([ad-hoc runs](docs/adhoc-runs.md)), on these
boards:

| board | SoC | LAVA device type | U-Boot on the downstream firmware |
|---|---|---|---|
| Qualcomm RB3 Gen 2 | QCS6490 (Kodiak) | `qcs6490-rb3gen2` | replaces UEFI |
| Arduino VENTUNO Q | QCS8275 (Monaco) | `monaco-arduino-monza` | replaces UEFI |
| Arduino UNO Q | QRB2210 (Agatti) | `qrb2210-arduino-imola` | chainloaded by ABL |
| Qualcomm QCS615 Ride | QCS615 (Talos) | `qcs615-ride` | replaces UEFI |
| Qualcomm IQ-9075 EVK | QCS9075 (Lemans) | `lemans-evk` | replaces UEFI |

The nightly tests upstream `main` as published.
Nothing is patched in to make a board pass. A failure stays a
failure until upstream fixes it.

Automatic intake of every series from the list and U-Boot's own test.py
on the boards follow in later phases.

## Reading the dashboard

The page polls `index.json` once a minute, so a run is visible while it
moves through `queued`, `building`, `flashing`, `testing` and `done`
(or `cancelled` / `error` when its workflow was cancelled or failed). It
has three sections: **Nightly** (per base branch, with the history of
every board), **Ad-hoc runs** (per stacked series) and **Pin-candidate
runs** (a newer downstream firmware release against the current pin).

**The matrix** has one cell per board and firmware stack for the latest
nightly of the branch selected above it (`main` or `master`):

- *state*: where the run is for that cell, with the LAVA queue position
  while it waits, or why it was skipped (for example, no `LAVA_TOKEN`).
- *fingerprint*: every build carries a fresh fingerprint
  (`ubci-<run id>-<attempt>-<stack>-<board>`) in its version string. The
  job passes this gate only when the board's console shows U-Boot (and, on
  the open stack, TF-A BL31 and OP-TEE) with this cell's fingerprint, and
  the pinned BL2 with its own, on the first boot and on the boot that
  starts Linux. The nightly matrix reports which boot lacked verification.
  A missing banner can mean the board stopped before printing it. Check
  the console for a different fingerprint before diagnosing a stale flash.
- *boots Linux*: the first-class verdict. Yes means the board reached a
  login prompt on the pristine linux-next payload. No comes with where it
  stopped (no kernel output after the bootloader handed off, kernel
  console never came up, an early panic, no login prompt), the last
  console lines and a link to that line in the LAVA log.
- *cases*: passed, failed and skipped test cases (U-Boot commands, Linux
  smoke checks, the fingerprint gates), flaky
  ones marked.
- *board fragment not on this base*: a board fragment the board's series
  adds (`arduino-ventuno-q.config` and the like) is not in the tested
  tree, so the cell tests the base without it and never reads as testing
  the series.
- *boot chain*: every stage of the boot, green when it is upstream
  (TF-A, OP-TEE, U-Boot, Linux), amber when downstream (XBL, QTEE,
  Gunyah, ABL, a pre-built SPL).
- *boot → Linux*: the time from power-on to "Booting Linux" of the job's
  cold boot (or, for runs before cold boots were recorded, of the boot
  after U-Boot's reset, labelled "warm reset"), with "▲ slower" or
  "▼ faster" and the difference when it moved against the baseline by
  more than that series' own noise ([docs/boot-time.md](docs/boot-time.md)).
- *distance to upstream*: for the open stack, how many patches each pinned
  component carries on top of its upstream. The detail view lists each one
  with its review link. Zero everywhere is the goal.

A red banner above the matrix means a Linux boot regression (the baseline
booted, this run did not); an amber one means an upstream gap (the
baseline does not boot either). For a nightly the baseline is the previous
nightly of the same branch; for an ad-hoc run it is the latest nightly of
its base branch.

**Boot time** has one card per board for the branch selected above it:
bars of the latest boot to "Booting Linux" per firmware stack and the
board's stock firmware (its lab health checks), split into XBL, the
secure world or hypervisor, and the bootloader, and the history of the
time to "Booting Linux" with every point linked to its line in the LAVA
log (hover for every stage; a table under each card lists them all). A
row above the cards selects the boot kind: cold boot, warm reset or warm
reboot, never mixed.

**Ad-hoc runs** list each requested stack (every series with its version
and patch count, or the patch that did not apply) and per cell the
difference against that baseline: new failures, new passes and the boot
verdict.

**Host checks** list the results of buildman (every snapdragon board,
warnings as errors), the defconfig and fragment combinations, checkpatch on
the day's new commits, the docs build with warnings as errors, test.py on
sandbox and QEMU, the image sizes, and a check that the pins' carried
lists are current.

**Detail** (click a cell or an ad-hoc or pin-candidate row) shows exactly
what ran, each piece linked: the U-Boot tree and commit with every series
applied on it (lore links) and the configs used; the downstream package
(release, every archive with its download link and sha256, the meta layer
commit); the TF-A and OP-TEE repositories and commits; linux-next's tag
and commit, config and DTB source. Then the boot chain, the boot verdict
with the console tail, and every case with its history over the recent
nightlies (oldest left).

## Running it locally

Everything runs in the build container, the same one the CI runners use:

    docker compose -f docker/compose.yaml build
    docker compose -f docker/compose.yaml run --rm ci python3 -m pytest -q tests
    docker compose -f docker/compose.yaml run --rm ci scripts/dry-run.sh /build/dry-run

The dashboard's browser tests run in their own image:

    docker build -t u-boot-ci-dashboard:1 -f docker/Dockerfile.dashboard docker
    UBCI_IMAGE=u-boot-ci-dashboard:1 scripts/in-container.sh python3 -m pytest -q tests/test_dashboard.py

The dry run renders the LAVA job of every board and stack (validated by
LAVA when `LAVA_TOKEN` is set), builds the dashboard from sample
results into `../work/dry-run/site` (serve it with any static server), and
runs the CI job's script (`scripts/run-all.sh`) with stand-ins for the
checks and builds, once passing and once with a check and a build forced
to fail, to show that every step still runs and the job fails at the end.
Building a real run: see [docs/architecture.md](docs/architecture.md).

## Documentation

- [Architecture](docs/architecture.md): pipeline, jobs, the security
  split, the LAVA job flow and the boundary of the shared `fwci` package.
- [Boards](docs/boards/): per-board boot paths and known gaps.
- [Firmware stacks](docs/firmware-stacks.md): downstream and open, pins,
  distance to upstream.
- [How pins are updated](docs/pins.md): the downstream pin watcher and its
  validation, open-stack pins.
- [Linux payload](docs/linux-payload.md): what the boards boot.
- [Results schema](docs/results-schema.md): the run document.
- [Boot time](docs/boot-time.md): how boot time is measured, compared
  and shown.
- [Ad-hoc runs](docs/adhoc-runs.md): testing stacked series.
- [Flake policy](docs/flake-policy.md): flakes, allowlisted kernel
  errors, known gaps.
- [Adding a board](docs/adding-a-board.md).
- [GitHub and lab setup](docs/setup.md): environments, secrets,
  variables, permissions.
