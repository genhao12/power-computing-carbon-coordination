"""Exercise dispatch and failure paths offline. Live acceptance is a separate -Smoke run."""
import json
from pathlib import Path
import shutil
import subprocess
import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest

from research_team import codex
from research_team.codex import MODEL, REPORT, ROLES, ROOT, SPECIALISTS, TeamError, read_config
from research_team.workflow import Team


def fake(active, *, redo=(), fail="", barrier=None, repeat=False):
    reviews = []

    def answer(role, prompt, schema, write, timeout):
        name = role["name"]
        meta = dict(
            model=MODEL, session_id=uuid4().hex, sandbox="workspace-write" if write else "read-only"
        )
        if name == "coordinator":
            return (
                dict(
                    goal="核对",
                    acceptance="有证据",
                    assignments={k: ("do " + k if k in active else "") for k in SPECIALISTS},
                ),
                meta,
            )
        if name == "verifier":
            assert not write and all(f"found {k}" in prompt for k in active)
            revise = bool(redo and (not reviews or repeat))
            reviews.append(1)
            return (
                dict(
                    status="revise" if revise else "pass",
                    redo=list(redo) if revise else [],
                    summary="核对等待时间" if revise else "验收通过",
                    evidence=["summary.csv"],
                ),
                meta,
            )
        if name == "publication":
            assert all(f"found {k}" in prompt for k in active if k != "publication")
        elif barrier:
            barrier.wait(timeout=5)
        if reviews:
            assert "核对等待时间" in prompt
        return (
            dict(
                status="blocked" if name == fail else "ok",
                summary=f"found {name}",
                evidence=[name + ".csv"],
            ),
            meta,
        )

    return answer


def run_state(folder):
    return json.loads((folder / "run.json").read_text(encoding="utf-8"))


def test_exact_native_roles_and_model(tmp_path):
    assert set(read_config()) == set(ROLES)
    assert len(ROLES) == 6
    shutil.copytree(ROOT / ".codex", tmp_path / ".codex")
    role = tmp_path / ".codex/agents/workload.toml"
    role.write_text(role.read_text(encoding="utf-8").replace(MODEL, "unexpected"), encoding="utf-8")
    with pytest.raises(TeamError, match="模型"):
        read_config(tmp_path)
    role.unlink()
    with pytest.raises(TeamError, match="清单"):
        read_config(tmp_path)


def test_parallel_readers_handoff_and_review(tmp_path):
    out = tmp_path / "all"
    team = Team(out, transport=fake(SPECIALISTS, barrier=threading.Barrier(3)))
    assert team.run("核对", all_roles=True) == "验收通过"
    state = run_state(out)
    calls = state["calls"]
    assert state["status"] == "passed"
    assert len(calls) == len(set(c["session_id"] for c in calls)) == 6
    assert all(c["model"] == MODEL and c["sandbox"] == "read-only" for c in calls)
    assert [c["role"] for c in calls[-2:]] == ["publication", "verifier"]
    assert "found publication" in (out / "report.md").read_text(encoding="utf-8")


def test_only_relevant_expert(tmp_path):
    out = tmp_path / "single"
    Team(out, transport=fake(["workload"])).run("核对等待时间")
    assert run_state(out)["selected"] == ["coordinator", "workload", "verifier"]


def test_revise_only_target_and_refresh_dependent_report(tmp_path):
    out = tmp_path / "redo"
    Team(out, transport=fake(SPECIALISTS, redo=["grid_carbon"])).run("核对")
    assert [c["role"] for c in run_state(out)["calls"] if c["round"] == 2] == [
        "grid_carbon",
        "publication",
        "verifier",
    ]


@pytest.mark.parametrize("redo,repeat", [(["experiment"], False), (["workload"], True)])
def test_unassigned_or_repeated_rework_never_passes(tmp_path, redo, repeat):
    out = tmp_path / "reject"
    with pytest.raises(TeamError, match="验收"):
        Team(out, transport=fake(["workload"], redo=redo, repeat=repeat)).run("核对")
    assert run_state(out)["status"] == "failed"
    assert not (out / "report.md").exists()


def test_failed_writer_stops_future_changes(tmp_path):
    out = tmp_path / "apply"
    team = Team(out, apply=True, transport=fake(SPECIALISTS, fail="experiment"))
    with pytest.raises(TeamError, match="未完成"):
        team.run("修改")
    state = run_state(out)
    assert state["workers"] == 1
    assert [(c["role"], c["sandbox"]) for c in state["calls"]] == [
        ("coordinator", "read-only"),
        ("experiment", "workspace-write"),
    ]


@pytest.mark.parametrize(
    "problem", ["empty", "wrong_model", "bad_schema", "partial", "duplicate", "no_evidence"]
)
def test_fail_closed(tmp_path, problem):
    out = tmp_path / "bad"

    def corrupt(*args):
        reply, meta = fake([] if problem == "empty" else ["workload"])(*args)
        if problem == "bad_schema":
            reply["unexpected"] = 1
        if problem == "wrong_model":
            meta["model"] = "wrong"
        if problem == "duplicate":
            meta["session_id"] = "same"
        if problem == "no_evidence" and args[0]["name"] == "workload":
            reply["evidence"] = []
        return reply, meta

    with pytest.raises(TeamError):
        Team(out, transport=corrupt).run("核对", all_roles=problem == "partial")
    assert run_state(out)["status"] == "failed"
    assert not (out / "report.md").exists()


@pytest.mark.parametrize(
    "failure", ["timeout", "wrong_model", "wrong_mode", "missing_session", "json", "credits", None]
)
def test_cli_transport(monkeypatch, failure):
    monkeypatch.setattr(codex, "native_cli", lambda: "codex")

    def cli(cmd, **kwargs):
        assert cmd[cmd.index("--model") + 1] == MODEL
        assert cmd[cmd.index("--sandbox") + 1] == "read-only"
        assert cmd[-1] == "-" and kwargs["input"].decode() == "核查"
        if failure == "timeout":
            raise subprocess.TimeoutExpired(cmd, 1)
        if failure == "credits":
            return SimpleNamespace(returncode=1, stderr=b"ERROR: out of credits")
        path = Path(cmd[cmd.index("--output-last-message") + 1])
        path.write_text("bad" if failure == "json" else '{"status":"ok"}', encoding="utf-8")
        model = "other" if failure == "wrong_model" else MODEL
        sandbox = "workspace-write" if failure == "wrong_mode" else "read-only"
        banner = f"model: {model}\nsandbox: {sandbox}\n"
        if failure != "missing_session":
            banner += "session id: abc-123\n"
        return SimpleNamespace(returncode=0, stderr=banner.encode())

    monkeypatch.setattr(subprocess, "run", cli)
    args = (read_config()["verifier"], "核查", REPORT, False, 1)
    if failure:
        with pytest.raises(TeamError):
            codex.invoke(*args)
    else:
        answer, meta = codex.invoke(*args)
        assert answer["status"] == "ok" and meta["session_id"] == "abc-123"
