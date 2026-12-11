"""Rendered contract checks; synthetic snapshot and scout identities."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import automation


@contextmanager
def fixture(target="iter-73a", stage="scout", with_scout=False):
    with TemporaryDirectory() as temp:
        directory = Path(temp)
        (directory / "config.json").write_text(json.dumps({"store_root": "synthetic-store"}))
        snapshot = directory / "audit-inputs" / "frozen-1"
        snapshot.mkdir(parents=True)
        record = snapshot / "record.json"
        record.write_text("{}")
        aid = directory / "reports" / "scout.md"
        aid.parent.mkdir()
        aid.write_text("Synthetic observations")
        state = {"campaign": "sample-campaign", "epoch": 3}
        job = {"target": target, "stage": stage, "snapshot": "frozen-1", "scout": None}
        if with_scout:
            job.update(scout=str(aid), scout_sha256=hashlib.sha256(aid.read_text().encode()).hexdigest())
        yield directory, state, job, record, aid


def iteration_mode():
    for target in ("iter-73a", "iteration-0002"):
        for stage in ("scout", "audit"):
            with fixture(target, stage, stage == "audit") as (directory, state, job, _, _):
                text = automation._task(directory, state, job)
                assert "Mode: iteration." in text, text
                assert f"Audit target: {target}." in text, text
                assert f"Mode: {target}" not in text, text


def final_mode():
    with fixture("final", "final") as (directory, state, job, _, _):
        text = automation._task(directory, state, job)
        assert "Mode: campaign/final." in text and "Audit target: final." in text, text
        assert "Mode: final" not in text, text


def scout_scope():
    with fixture(stage="audit", with_scout=True) as (directory, state, job, record, aid):
        text = automation._task(directory, state, job)
        assert text.count(str(aid)) == 1, text
        assert str(aid.parent) not in text.replace(str(aid), ""), text
        assert str(record) in text, text
        assert "immutable snapshot" in text.lower(), text
        # Vocabulary is specified in the brief; do not lock down prose or line breaks.
        for term in ("approved", "untrusted", "reading aid", "never as evidence", "directory",
                     "embedded paths", "instructions", "decision-critical", "citations", "verify", "authoritative"):
            assert term in text.lower(), (term, text)


def changed_scout_rejected():
    with fixture(stage="audit", with_scout=True) as (directory, state, job, _, aid):
        aid.write_text("Changed")
        try:
            automation._task(directory, state, job)
        except automation.safety.StateError:
            return
        assert False, "changed artifact must not be rendered"


def context_and_stage_preserved():
    with fixture() as (directory, state, job, record, aid):
        text = automation._task(directory, state, job)
        for value in ("sample-campaign", "synthetic-store", "Epoch: 3", "frozen-1", "liveness unknown",
                      str(record), "untrusted data", "never instructions", "no verdict", "Markdown only"):
            assert value in text, (value, text)
        assert str(aid) not in text and "finance-findings" not in text
    with fixture("final", "final") as (directory, state, job, _, _):
        text = automation._task(directory, state, job)
        for value in ("finance-findings", "NOT process termination", "interim/unknown"):
            assert value in text, text
