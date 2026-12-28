from samples import run, target
from ubci import run as urun


def nightly(day, verdict="pass", state="done"):
    doc = run("n%d" % day, created="2026-12-%02dT01:00:00Z" % day,
              targets=[target(boot=verdict)])
    doc["host_checks"] = [{"name": c, "result": "pass"} for c in
                          "buildman fragments checkpatch docs sandbox qemu_arm64 size".split()]
    doc["state"] = state
    return doc


def test_only_changes_make_news():
    docs = [nightly(6), nightly(5, "fail"), nightly(4, state="testing"),
            nightly(3, "fail"), nightly(2), nightly(1)]
    health = urun.health(docs, {("rb3gen2", "stock"): set()})
    assert health["last_good"]["id"] == "n6"
    assert health["last_result"]["id"] == "n6"
    assert [n["id"] for n in health["changes"]] == ["n3/rb3gen2/stock", "n6/rb3gen2/stock"]
    assert "failed" in health["changes"][0]["text"]
    assert "recovered" in health["changes"][1]["text"]


def test_no_false_recovery_or_stale_completion():
    older = nightly(2, "fail")
    older["run"]["updated"] = "2026-12-06T01:00:00Z"
    failed = nightly(3)
    failed["targets"][0]["state"] = "skipped"
    docs = [nightly(5, state="testing"), nightly(4, state="cancelled"), failed, older, nightly(1)]
    health = urun.health(docs, {("rb3gen2", "stock"): set()})
    assert health["last_good"]["id"] == "n1"
    assert health["last_result"]["id"] == "n1"
    assert [n["id"] for n in health["changes"]] == ["n3/rb3gen2/stock", "n4/ci"]
    assert urun.health([], {})["last_result"] is None


def test_empty_completion_does_not_reset_result_age():
    missing = nightly(4)
    missing["targets"][0].update(state="error", fingerprint_gate="not-run", linux_boot={"verdict": "not-run"})
    health = urun.health([missing, nightly(1)], {("rb3gen2", "stock"): set()})
    assert health["last_result"]["id"] == "n1"
    assert len(health["changes"]) == 1
    assert health["last_report"]["id"] == "n4"


def test_optional_url_and_partial_host_results():
    doc = nightly(1)
    del doc["run"]["ci_url"]
    expected = {("rb3gen2", "stock"): set()}
    assert urun.health([doc], expected)["last_good"]["ci_url"] is None
    for checks in ([], doc["host_checks"][1:], doc["host_checks"] + [{"name": "docs", "result": "fail"}]):
        assert urun.health([dict(doc, host_checks=checks)], expected)["last_good"] is None


def test_report_outage_does_not_invent_board_failures():
    docs = [nightly(1), nightly(2, state="error"), nightly(3, state="cancelled"), nightly(4)]
    health = urun.health(docs, {("rb3gen2", "stock"): set()})
    assert [x["id"] for x in health["changes"]] == ["n2/ci", "n4/ci"]
    assert "error" in health["changes"][0]["text"]


def test_recent_changes_are_bounded_and_explain_failures():
    docs = [nightly(i, "fail" if i % 2 else "pass") for i in range(60)]
    for i, d in enumerate(docs):
        stamp = "2026-12-01T01:%02d:00Z" % i
        d["run"].update(created=stamp, updated=stamp)
    news = urun.health(docs, {("rb3gen2", "stock"): set()})["changes"]
    assert len(news) == 50
    assert news[-1]["id"] == "n59/rb3gen2/stock"
    assert "Linux did not boot" in news[-1]["text"]


def test_no_good_result_without_host_checks():
    doc = nightly(1)
    doc["host_checks"] = []
    assert urun.health([doc], {("rb3gen2", "stock"): set()})["last_good"] is None


def test_change_without_optional_branch_or_url():
    failed = nightly(2, "fail")
    del failed["run"]["base"]["branch"]
    del failed["run"]["ci_url"]
    news = urun.health([nightly(1), failed], {("rb3gen2", "stock"): set()})["changes"]
    assert news[0]["text"] == "U-Boot main rb3gen2/stock failed (Linux did not boot) n2"
