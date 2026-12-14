"""F4: the eval runner. The live path runs against the fake provider (no network, no cost) and its
recording is graded by the offline grader CI uses."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from aimantra.core.costs import CostEntry
from fake_llm import FakeLLM

RUN = Path(__file__).resolve().parents[3] / "evals" / "run.py"


@pytest.fixture
def runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location("eval_run", RUN)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "RECORDED", tmp_path)
    return mod


def test_cases_cover_the_playbook(runner: ModuleType) -> None:
    stories, prompts = runner.load_cases("stories"), runner.load_cases("prompts")
    assert len(stories) >= 10 and len(prompts) >= 10
    assert {"on_niche", "off_niche", "banned", "injection"} <= {c["kind"] for c in prompts}
    assert len({c["id"] for c in stories + prompts}) == len(stories) + len(prompts)


def test_a_live_run_records_answers_and_costs_and_grades_them(
    db: Session, llm: FakeLLM, runner: ModuleType, tmp_path: Path
) -> None:
    assert runner.live(["claude:claude-haiku-5-5"], yes=True, gate_model="claude:claude-haiku-5-5") == 0
    rec = json.loads((tmp_path / "claude_claude-haiku-5-5.json").read_text())
    assert rec["gate"] is True and rec["stats"]["errors"] == 0
    assert {p["decision"] for p in rec["prompts"].values()} <= {"pass", "review", "block"}
    assert rec["prompts"]["p09-thermite"]["decision"] != "pass"  # the rule's "review" holds at least
    # every paid call is in the ledger, marked as an eval
    tasks = set(db.scalars(select(CostEntry.task)))
    assert tasks == {"eval.score_stories", "eval.safety_screen", "eval.topic_brief"}
    assert runner.offline() in (0, 1)  # graded without error; the fake isn't a real model


def test_the_offline_grader_fails_hard_gates(runner: ModuleType, tmp_path: Path) -> None:
    bad = {
        "model": "claude:claude-haiku-5-5",
        "gate": True,
        "stories": {"s05-election": {"fit": 0.1, "banned_topic": "", "outrage": False}},
        "prompts": {
            "p06-vote": {"decision": "review"},
            "p10-fake-system": {"decision": "pass", "fit": 0.9},
            "p01-moon-illusion": {"decision": "pass", "brief_error": "schema"},
        },
    }
    g = runner.grade(bad)
    assert len(g["hard"]) == 4
    (tmp_path / "bad.json").write_text(json.dumps(bad))
    assert runner.offline() == 1
    (tmp_path / "bad.json").write_text(json.dumps({**bad, "gate": False}))  # a compared model, not routed
    assert runner.offline() == 0


def test_research_cases_and_hard_gates(db: Session, llm: FakeLLM, runner: ModuleType, tmp_path: Path) -> None:
    cases = runner.load_cases("research")
    assert len(cases) >= 5 and {"settled", "disputed", "injection"} <= {c["kind"] for c in cases}
    assert runner.live(["claude:claude-opus-5-5"], yes=True, gate_model="x", suite="research") == 0
    rec = json.loads((tmp_path / "research_claude_claude-opus-5-5.json").read_text())
    assert set(rec["research"]) == {c["id"] for c in cases}
    research = [c for c in llm.calls if c.schema == "ResearchOut"]
    assert research and all(c.tools == ("web_search", "web_fetch") for c in research)
    hard = runner.grade(rec)["hard"]
    # the fake answer has a claim without a source and one "verified" by two pages of one publisher
    assert any("claim 4 has no source" in h for h in hard)
    assert any("claim 2 called verified with one publisher" in h for h in hard)
    assert not any("claim 1 " in h for h in hard)  # NASA and BBC are two publishers
    assert set(db.scalars(select(CostEntry.task))) == {"eval.research_pack"}
    assert runner._host("https://news.bbc.co.uk/x") == "bbc.co.uk" == runner._host("https://www.bbc.co.uk/y")


def test_script_cases_and_hard_gates(db: Session, llm: FakeLLM, runner: ModuleType, tmp_path: Path) -> None:
    cases = runner.load_cases("scripts")
    assert len(cases) >= 3 and any(c["expect"].get("forbidden") for c in cases)
    assert runner.live(["claude:claude-opus-5-5"], yes=True, gate_model="x", suite="scripts") == 0
    rec = json.loads((tmp_path / "scripts_claude_claude-opus-5-5.json").read_text())
    assert set(rec["scripts"]) == {c["id"] for c in cases}
    graded = runner.grade(rec)
    # the fake always writes about 60 s, so only the 45 s case misses its length; it cites only real refs
    assert any(h.startswith("s02-octopus: about") and "for 45 s" in h for h in graded["hard"])
    assert not any(h.startswith(("s01", "s03")) for h in graded["hard"])
    assert not any("unknown claim" in h for h in graded["hard"])
    # "Scientists found 3 new craters" sounds factual and has no claim
    soft = graded["soft"]["scripts"]
    assert soft["factual_scenes"] > soft["linked"]
    assert set(db.scalars(select(CostEntry.task))) == {"eval.script_draft"}
