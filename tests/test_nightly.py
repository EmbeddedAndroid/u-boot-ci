import copy
import json

import pytest

from fwci import lava_jobs
from ubci import config, jobs, run


@pytest.fixture(scope="module")
def verified(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("night") / "run.json")
    run.main(["new", path, "--id", "night", "--commit", "a" * 40, "--fingerprint", "night"])
    doc = run.load(path)
    required = run.required_boots()
    for t in doc["targets"]:
        b = config.board(t["board"])
        if (t["board"], t["stack"]) not in required:
            t["state"] = "skipped"
            continue
        expected = jobs.gate_expect(b, t["stack"], t["fingerprint"])
        t.update(state="done", fingerprint_gate="pass", linux_boot={"verdict": "pass"},
                 cases=[dict(name=lava_jobs.case_name(k), suite=s, result="pass")
                        for s in run.GATE_SUITES for k in expected])
    doc["state"] = "done"
    return doc


@pytest.fixture
def green(verified, tmp_path):
    return str(tmp_path / "run.json"), copy.deepcopy(verified)


def test_verified_matrix(green):
    path, doc = green
    assert sum(t["state"] == "done" for t in doc["targets"]) == 12
    with open(path, "w") as f:
        json.dump(doc, f)
    run.main(["gate", path])


@pytest.mark.parametrize("failure", ["skipped", "error", "missing", "duplicate", "incomplete",
                                    "fingerprint", "no-reset", "partial", "linux"])
def test_each_configured_stack_is_required(green, failure, capsys):
    path, doc = green
    t = doc["targets"][1]
    if failure == "missing":
        doc["targets"].remove(t)
    elif failure == "duplicate":
        doc["targets"].append(t)
    elif failure == "incomplete":
        doc["state"] = "testing"
    elif failure == "fingerprint":
        t["fingerprint_gate"] = "fail"
    elif failure == "no-reset":
        t["cases"] = [c for c in t["cases"] if not c["suite"].endswith("-reset")]
    elif failure == "partial":
        t["cases"].pop()
    elif failure == "linux":
        t["linux_boot"]["verdict"] = "fail"
    else:
        t["state"] = failure
    with open(path, "w") as f:
        json.dump(doc, f)
    with pytest.raises(SystemExit) as e:
        run.main(["gate", path])
    assert e.value.code == 1
    assert ("testing" if failure == "incomplete" else "rb3gen2/open") in capsys.readouterr().out


def test_only_series_specific_configs_are_exempt():
    configured = {(name, stack) for name in config.project()["boards"]
                  for stack in config.board(name)["u-boot"]}
    expected = set(run.required_boots())
    assert configured - expected == {("lemans-evk", "spl"), ("shikra-iqs-evk", "stock")}
    assert {("sm8750-mtp", "open"), ("kaanapali-mtp", "open")} <= expected


def test_read_carry_once(tmp_path, monkeypatch):
    import builtins
    files = []

    def record(path, *args, **kwargs):
        if str(path).endswith("carry.yaml"):
            files.append(path)
        return builtins.open(path, *args, **kwargs)

    monkeypatch.setattr(run, "open", record, raising=False)
    run.main(["new", str(tmp_path / "n"), "--id", "n", "--commit", "a" * 40, "--fingerprint", "n"])
    assert len(files) == 1
