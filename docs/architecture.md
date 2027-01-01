# Architecture

## Pipeline

A run is `.github/workflows/run.yml`, a reusable workflow with the base
branch (`main` or `master`), the kind (`nightly` or `adhoc`) and, for an
ad-hoc run, the series to stack on the base
([adhoc-runs.md](adhoc-runs.md)). `nightly.yml` calls it once each night on main; `adhoc.yml` (workflow_dispatch) and `adhoc-issue.yml`
(an issue form, started by the `adhoc-approved` label) call it for
ad-hoc runs.

Jobs run in sequence, each on its own self-hosted CIL runner.
The shape label selects CPUs, RAM and disk. Fork pull requests are
dropped before they reach a runner. The two build jobs (`run.yml`'s
`ci` and `pin-candidate.yml`'s `build`) use x86 runners. The request,
prepare, submit, collect, finalize, pin watcher and test jobs use `arm64` and
`host-8` together. The bridge must support `host-<id>` before enabling
these workflows. A busy host queues the request.

Every job builds a container from `docker/` and runs the repository's
commands in it (`scripts/in-container.sh`), the same container used
locally: the CI image for `ci`, the control image (`--target control`:
git, curl, b4 and the Python of the run document and the LAVA client)
for `prepare`, `submit`, `collect`, `finalize` and the pin watcher. Both pin
workflows install the native GitHub CLI with `scripts/ensure-gh.sh`.
The tests use the full CI and dashboard images on arm64.

| job | runner | runs U-Boot code | secrets | does |
|---|---|---|---|---|
| prepare | CIL arm64, `host-8`, `2c-4g-20g` | no | none (writes gh-pages) | resolves the branch commit, the newest linux-next tag and the latest nightly of that branch (the baseline); for an ad-hoc run fetches the series with b4 and applies them with `git am` (`ubci.stack`); creates the run document (`ubci.run new`) and publishes it, state `building` |
| ci | CIL xeon, `32c-32g-200g` | yes | none | builds pristine linux-next and the initramfs once per tag and config (Actions cache, [linux-payload.md](linux-payload.md)) and uploads them, then `scripts/run-all.sh`: applies the stack of an ad-hoc run, runs the host checks (`scripts/host-check.sh`: carry, buildman, fragments, checkpatch, docs, sandbox and QEMU test.py), builds every queued board and stack (`scripts/build-target.sh`: U-Boot with the run fingerprint, for the open stack TF-A BL31 + OP-TEE from the pins and the FIP, the ESP with the UKI, the qcomflash package) and sizes every build |
| submit | CIL arm64, `host-8`, `2c-4g-20g` | no | environment `lava-hw`: `LAVA_TOKEN`, BL2 pins, the private store token (writes gh-pages) | records the Linux payload and the host checks, adds the BL2 to the open-stack packages (and for a private board BL2, BL31 and OP-TEE with the FIP around U-Boot, [private-firmware.md](private-firmware.md)), uploads each package to the LAVA artifact store, submits the jobs (device choice and cap below), publishes the job IDs and exits |
| collect | same as submit | no | same as submit | reads the published run and the original package artifact, collects results, submits deferred targets and applies the nightly gate |
| finalize | CIL arm64, `host-8`, `2c-4g-20g`, only when the run ended before `collect` did | no | none (writes gh-pages) | closes the published run document (`ubci.run close`): the run and its unfinished targets become `cancelled` after a cancel, `error` after a failure, with the reason |

`run-all.sh` runs every step whatever the earlier ones did: a failing check,
a check that could not run or a failed build is recorded and the next step
runs. A failed carry comparison warns because upstream distance can
change without a pin change and the comparison needs a live fetch.
Refresh it with `python3 -m ubci.carry`. Missing results, check crashes
and other failures still fail the job. Each check leaves its
`<check>.json` (result and summary) and `<check>.log`, each build its
`build-<board>-<stack>.log`, all in the `<base>-host` artifact; the packages
are the `<base>-packages` artifact, and a failed build leaves no package.
A target without a package gets `<board>-<stack>.build.json` in that
artifact instead: `fail` with the last line of its build log (the submit
job marks it `error` with that reason), or `skip` when the tree does not
have the board at all, its device tree or a config missing
(`python3 -m ubci.config missing`; `master` before a board's DT was
imported): that target is `skipped` with "board not in this base: ..." and
does not fail the job.
When the stack of an ad-hoc run does not apply, only carry and size run.
`submit` starts when `ci` failed too (`!cancelled()`), so the host checks
and the boards that did build still reach the dashboard and LAVA; it does
not start after a cancel. `finalize` is the one job that does, and it
also starts on failure before a closed report is published: without it the run
document stays `building` or `testing` on the dashboard for ever. A LAVA
job of a cancelled run is not cancelled; its target says it was not
collected.

The security split: list patches are untrusted code, so `ci`, the only job
that builds or executes it, holds no secret, declares no environment, gets
a read-only token and does not leave that token in the checkout
(`persist-credentials: false`). It saves the Linux payload to the Actions
cache and uploads it before the first patch is applied, so a series cannot
change the kernel later runs boot, or its own. `prepare` writes gh-pages;
it applies patches but runs nothing from them. Only hardware jobs declare an environment
([setup.md](setup.md)): `lava-hw`, which deploys from `main` only, for
the nightly and ad-hoc runs; `lava-pr`, which waits for a reviewer, for
the pin-candidate job that runs PR-branch code.
The hardware jobs only move the packages `ci` produced (opaque bytes)
to LAVA and read results back. They never execute them. For a private
board the submitting job wraps the U-Boot bytes in a FIP and signs that with the
pinned tools, which is the reason the internal images never meet the
code under test ([private-firmware.md](private-firmware.md)). Console text that
comes back is data: the dashboard sets it as text, never as HTML. The
host-check results `ci` reports are data from untrusted code too: a
series can fake its own run's results, never another run's.

Each job is pinned to a device: the submit job picks a board of the
device type in Good health, idle ones first, leaving out the devices
`config/project.yaml` `lava.exclude_devices` names (the production
boards, `*-production-*`, and boards with a known fault, each with the
jobs that show it). The in-flight cap (`lava.max_in_flight` per
device type) counts the whole lab's u-boot-ci jobs, queued and running,
so the `main` nightly and ad-hoc runs together never hold
more boards than that. The device list does not say which devices the
LAVA user may submit to; LAVA refuses a job pinned to one it may not
("You do not have permission to submit jobs to device ..."), creating no
job, and the submit job then picks the next device. A target whose every
healthy device refused is `error` with the devices named. Any other refusal
(an HTTP 4xx answer, no job created) is `error` with LAVA's message. A
submit that fails without an answer marks the target `error` ("submit
outcome unknown") and is never resubmitted, so a job is never duplicated.

When `LAVA_TOKEN` is not set the submit job marks every hardware cell
`skipped` with the reason and publishes the host checks alone.

## Hardware tests

Per board and firmware stack, one LAVA job (`ubci/jobs.py`), public, at
low priority:

1. Flash the package with qdl (full layout, as the lab's own images do).
2. Power on; **fingerprint gate** from XBL's `SBL1, End` to U-Boot's
   `DRAM:` line: U-Boot (downstream firmware stack), or BL2 or SPL (pinned fingerprint), BL31,
   OP-TEE and U-Boot (open) must each print their fingerprint.
3. Stop autoboot and run the **U-Boot checks** of the board config
   (`version`, `bdinfo`, `dm tree`, `clk dump`, storage, `usb tree`,
   `efidebug dh`, `bootflow scan -l`), then `reset`. Each command line
   ends with an `echo` of an end marker and its step waits for that
   marker, not for the `=> ` prompt, after one sync step that does
   nothing else: a stray prompt (line noise run as a command at the first
   prompt) cannot shift the checks onto each other's output, and no
   command is typed while U-Boot is still printing.
4. The gate again on that boot (the fingerprint gate passes only when
   both boots show the build), then U-Boot autoboots (its default
   `bootefi bootmgr`) the UKI from the ESP.
5. **Linux**: the version banner must name the linux-next tag; login at
   the Buildroot prompt (the "boots Linux" verdict); smoke checks: the
   tag in `/proc/version`, all CPUs online, modules loaded, no kernel
   errors (`dmesg` level 0-3, less the allowlisted firmware-file lines of
   `config/known-errors.yaml`, [flake-policy.md](flake-policy.md)), the
   board's storage readable, USB, a network interface. A case the board
   config lists under `known_gaps` (RB3 Gen 2 USB) is reported `skip`
   with the gap as its note, not as a failure.
6. `reboot`: the gate a third time and a second login (warm reset path).
7. `poweroff`.
8. **Cold boot**: power on again, the gate a fourth time
   (`firmware-fingerprint-cold`, reported as cases like the reboot gate
   but not counted in the fingerprint gate: the job flashed once, so a
   banner missing there means the boot hung, which its boot time shows),
   autoboot to the login prompt without stopping anywhere,
   `poweroff`; the job ends there. This is the boot the target's boot
   time is judged by ([boot-time.md](boot-time.md)): the first power-on
   stops at the U-Boot prompt for the checks and can retrain DDR after
   the flash, the later boots are warm.

The Linux the boards boot is a pristine linux-next (latest tag, upstream
arm64 defconfig, no patches, DTB and upstream overlays from the same tree).
Where linux-next lacks something a board needs, the case fails and the
dashboard says so; nothing is patched.

No job restores the lab's own image at the end, and the collector files
no recovery job when a job hangs, times out or ends Incomplete: the job
simply ends where it stopped. Every job starts by flashing its whole
package (step 1), so the next job, of this CI or the lab's health check,
never depends on what the one before left on the board. Lemans is the
one partial case: its package does not write the SAIL NOR, so the board
runs whatever SAIL NOR image the lab last flashed
([boards/lemans-evk.md](boards/lemans-evk.md)). Run documents from
before 2026-10-25 still carry the old per-target `restore` and
`recovery` fields; the schema accepts them as legacy.

U-Boot's own test.py on the boards (LAVA board sessions as the hooks) is
phase 3.

## Results

One run document per run, schema `fwci-run/1`
([results-schema.md](results-schema.md)). The collector
(`fwci.collect`) turns each LAVA job (record, results, log) into a target:
state, cases with links to their log lines, the fingerprint gate, the boot
verdict (`fwci.boot_verdict`) and, for a finished job, the boot times of
every boot in it (`fwci.boottime`, [boot-time.md](boot-time.md)). `fwci.baseline` compares the
run with its baseline per board and stack (new failures, new passes, still
failing, the boot verdict against the baseline's) and `fwci.flakes` marks
known flakes. `fwci.site` builds `index.json` from the run documents, and
`scripts/publish-site.sh` pushes them with the dashboard to the gh-pages
branch.

## Generic and U-Boot-specific code

`tf-a-ci` and `optee-ci` will reuse the framework, so it is split:

- `fwci/` holds nothing U-Boot specific and imports nothing from `ubci/`:
  the results schema (`schema.py`, `schema/run.schema.json`), LAVA job
  building blocks for "pinned components + one component under test"
  (`lava_jobs.py`: qdl flash, fingerprint gate over any banner prefixes,
  interactive bootloader and shell checks, login), the
  collector, the boot verdict, the baseline diff, the flake list, the
  distance to upstream (`carry.py`), the LAVA MCP client, the
  dashboard data (`site.py`) and the boot-time parser
  (`lava_boottime/`, see below). The dashboard page (`dashboard/`) only reads
  `index.json` and run documents.
- `ubci/` and `scripts/` are the U-Boot project: which boards and stacks,
  how a target is built and packaged, the job flow with U-Boot's prompt and
  checks, the run command line.
- `config/` is data: boards, pins, carried patches, flakes, project.

`fwci/lava_boottime/` is vendored, not written here: a byte copy of
the parser and platform files of lava-boottime, the tool that measures
per-stage boot times from LAVA's own console time stamps.
`scripts/vendor-boottime.sh <lava-boottime repository> <commit>` copies
them and records the commit and every file's sha256 in `VENDOR.json`;
`tests/test_boottime_vendor.py` fails when the copy differs from that
manifest, so a change is made in lava-boottime and vendored again.

A sibling CI copies or vendors `fwci/` and `dashboard/` and writes its own
equivalent of `ubci/` (the component it swaps, its banner prefixes, its
checks). Intake helpers (lore watcher, Gerrit and GitHub PR polling) come
in phase 2 and go to `fwci/` when they are generic.

## Local runs

The same steps run from a laptop: `scripts/build-target.sh` in the
container builds a target; `python3 -m ubci.run new|submit|collect|site`
drives a run with `LAVA_TOKEN` and the `PIN_BL2_*` values in the
environment. The phase-1 validation runs were submitted this way.

## Nightly verdict

Completion ends polling. The nightly requires every configured U-Boot
stack by default. Lemans SPL, Shikra stock and the two MTP boards need
U-Boot series absent from main, so they carry `nightly: false`. Remove
it when the series land. Ad hoc runs can already test them.
A missing device, token, build or target fails the nightly. A target
must finish, pass every expected banner check on first boot and reset,
and reach Linux. Unconfigured combinations such as a board without an
SPL config carry no boot requirement. Ad hoc runs retain their original
completion rules.

The collector records the fingerprint checks that ran. A job that
stops in U-Boot before reset can therefore record a first-boot pass.
For the required stacks the nightly gate and the latest matrix require
both boots. They report an unreached reset only when LAVA marked every
required reset check as never started. A missing or partial reset result
still fails verification.
A verified reset followed by a Linux failure reports the boot stage.

## Nightly changes

Read `branches.main.health` in the dashboard index. The last good
nightly passed all required boot and host checks. The result age
counts full days since the latest completed nightly with a fingerprint result, even
when the page has stopped publishing. Incomplete runs do not reset it.

A notifier can seed its cursor from `last_report.created` without
posting history. For each later entry in `changes` post `text` once,
deduplicating by `id`. Persist the cursor after processing all changes
for a run. Keep the cursor across restarts. The feed keeps the latest 50 changes.
If the cursor predates that window, replay the run documents before
advancing it. Report transitions for each required boot and one for CI
itself (missing or failed host checks, cancellation or workflow error).
A closed error or cancellation leaves prior board results intact. Ignore late results from
older runs and keep notification credentials outside the repository.

## Collection budget

Submit publishes one pass to the Pages branch. Collection needs the
original packages and pins because a second stack must wait for the
first to release its device slot. A target with a job ID or an unknown
submission outcome cannot be submitted again. Each collector makes
one pass and leaves. The `lava-hw` wait timer spaces passes by at
least 30 minutes without holding a runner ([setup.md](setup.md)).
There are at most twelve passes. The last one reads results after
at least six hours and starts no new jobs. Each pass has 20 minutes
for setup, collection and publication. A failed publish retries from
a fresh checkout. If that fails, stop before another submission can
use stale job IDs. Finalize records unfinished jobs without cancelling
them. A completed run is gated in the job that published it. A red
verdict on a published result needs no finalizer.
