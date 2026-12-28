import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("mode", ["done", "pending", "deferred", "unknown", "retry", "offline",
                                  "deadline", "last-result", "no-base", "read-error"])
def test_handoff(tmp_path, mode):
    shim = tmp_path / "stub"
    shim.write_text("""#!/bin/bash
echo "$*" >>calls
case $1 in
scripts/publish-site.sh)
    [[ $MODE != offline && ( $MODE != retry || $2 != site ) ]]
    exit $? ;;
esac
case $4 in
finished) [[ $MODE == done || -e collected ]] ;;
collect)
    [[ $MODE != read-error ]] || exit 1
    if [[ $MODE == last-result || -e sent ]]; then touch collected; fi ;;
submit) touch sent; [[ $MODE != unknown ]] ;;
esac
""")
    shim.chmod(0o755)
    sleep = tmp_path / "sleep"
    sleep.write_text("#!/bin/bash\ntouch slept\ntouch collected\n")
    sleep.chmod(0o755)
    runs = tmp_path / "site/runs"
    runs.mkdir(parents=True)
    (runs / "base.json").touch()
    (runs / ".json").touch()
    output = tmp_path / "output"
    output.touch()
    final = mode in ("deadline", "last-result")
    env = dict(os.environ, MODE=mode, CI_RUN=str(shim), GITHUB_OUTPUT=str(output),
               PATH=str(tmp_path) + ":" + os.environ["PATH"])

    def collect():
        return subprocess.run(["bash", ROOT / "scripts/collect.sh", "run.json", "packages",
                               "" if mode == "no-base" else "base", "last" if final else "more"],
                              cwd=tmp_path, timeout=10, env=env).returncode

    rc = collect()
    calls = (tmp_path / "calls").read_text()
    assert not (tmp_path / "slept").exists()
    assert bool(rc) == (mode in ("deadline", "offline"))
    if mode == "done":
        assert " submit " not in calls and "closed=true" in output.read_text()
        return
    assert calls.count(" collect ") == 1
    assert ("--baseline site/runs/base.json" in calls) == (mode != "no-base")
    assert "site/runs/.json" not in calls
    assert "publish-site.sh" in calls
    if final or mode == "read-error":
        assert " submit " not in calls
    else:
        assert calls.index(" collect ") < calls.index(" submit ") < calls.index("publish-site.sh")
    if mode == "retry":
        assert calls.count("publish-site.sh") == 2 and "site-checkout.sh" in calls
    if mode in ("deferred", "unknown"):
        assert not output.read_text()
        assert collect() == 0
        assert "closed=true" in output.read_text()
        assert (tmp_path / "calls").read_text().count(" submit ") == 1
    else:
        assert ("closed=true" in output.read_text()) == (mode == "last-result")
