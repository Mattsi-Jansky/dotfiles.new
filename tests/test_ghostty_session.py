import importlib.machinery
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "config/ghostty/ghostty-session"


@pytest.fixture
def gs(tmp_path, monkeypatch):
    loader = importlib.machinery.SourceFileLoader("ghostty_session", str(SCRIPT))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("ghostty_session", loader))
    loader.exec_module(module)
    monkeypatch.setattr(module, "STATE", tmp_path)
    monkeypatch.setattr(module, "CURRENT", tmp_path / "current.json")
    monkeypatch.setattr(module, "SESSIONS", tmp_path / "sessions")
    monkeypatch.setattr(module, "CLAUDE_HOME", tmp_path / "claude")
    return module


def _tab(cwd="/work", fg=None):
    return {"surface_id": "0x1", "started": 1, "cwd": cwd, "shell": "/usr/bin/nu", "fg": fg}


def _live(gs, tabs, ghostty=((100, 5),)):
    return {"boot_id": gs.boot_id(), "ghostty": [list(g) for g in ghostty], "tabs": tabs}


def test_parse_stat_copes_with_awkward_command_names(gs):
    raw = "42 (a b) c)) S 7 42 40 34817 99 4194304 " + " ".join(["0"] * 12) + " 5150 0"
    proc = gs.parse_stat(raw)
    assert (proc.pid, proc.ppid, proc.pgrp, proc.sid, proc.tty, proc.tpgid, proc.start) == (42, 7, 42, 40, 34817, 99, 5150)


def test_sh_wrapper_is_recognised(gs):
    assert gs.is_sh_wrapper(["/bin/sh", "-c", "nu --execute 'use ghostty *'"])
    assert not gs.is_sh_wrapper(["/usr/bin/nu", "--execute", "use ghostty *"])


def test_sync_saves_the_live_tabs(gs, monkeypatch):
    monkeypatch.setattr(gs, "scan", lambda: _live(gs, [_tab()]))
    monkeypatch.setattr(gs, "still_running", lambda snapshot: True)
    gs.sync()
    assert json.loads(gs.CURRENT.read_text())["tabs"] == [_tab()]


def test_sync_leaves_the_file_alone_when_nothing_changed(gs, monkeypatch):
    monkeypatch.setattr(gs, "scan", lambda: _live(gs, [_tab()]))
    monkeypatch.setattr(gs, "still_running", lambda snapshot: True)
    first = gs.sync()["saved_at"]
    assert gs.sync()["saved_at"] == first


def test_sync_archives_the_snapshot_of_a_ghostty_that_is_gone(gs, monkeypatch):
    monkeypatch.setattr(gs, "scan", lambda: _live(gs, [_tab("/before")]))
    monkeypatch.setattr(gs, "still_running", lambda snapshot: True)
    gs.sync()

    # Ghostty crashed and a new one is running with a single fresh tab.
    monkeypatch.setattr(gs, "scan", lambda: _live(gs, [_tab("/after")], ghostty=((200, 9),)))
    monkeypatch.setattr(gs, "still_running", lambda snapshot: False)
    gs.sync()

    [archived] = gs.archives()
    assert json.loads(archived.read_text())["tabs"][0]["cwd"] == "/before"
    assert json.loads(gs.CURRENT.read_text())["tabs"][0]["cwd"] == "/after"


def test_sync_archives_when_ghostty_is_not_running_at_all(gs, monkeypatch):
    monkeypatch.setattr(gs, "scan", lambda: _live(gs, [_tab()]))
    monkeypatch.setattr(gs, "still_running", lambda snapshot: True)
    gs.sync()
    monkeypatch.setattr(gs, "scan", lambda: _live(gs, [], ghostty=()))
    monkeypatch.setattr(gs, "still_running", lambda snapshot: False)
    assert gs.sync() is None
    assert len(gs.archives()) == 1 and not gs.CURRENT.exists()


def test_snapshot_from_another_boot_is_not_running(gs):
    assert not gs.still_running({"boot_id": "some-earlier-boot", "ghostty": [[1, 1]]})


def test_claude_session_is_resumed_when_its_transcript_exists(gs):
    session = "62e740dc-d061-4604-9216-cefb794b1421"
    project = gs.CLAUDE_HOME / "projects" / "-work"
    project.mkdir(parents=True)
    (project / f"{session}.jsonl").write_text("{}")
    tab = _tab(fg={"argv": ["claude"], "claude": {"id": session, "name": "work"}})
    assert gs.tab_plan(tab) == (f"claude --resume {session}", None)


def test_claude_session_without_a_transcript_is_only_prefilled(gs):
    tab = _tab(fg={"argv": ["claude"], "claude": {"id": "62e740dc-d061-4604-9216-cefb794b1421", "name": ""}})
    assert gs.tab_plan(tab) == (None, ["claude"])


def test_other_commands_are_prefilled_not_run(gs):
    assert gs.tab_plan(_tab(fg={"argv": ["npm", "run", "dev"]})) == (None, ["npm", "run", "dev"])
    assert gs.tab_plan(_tab()) == (None, None)


def test_nushell_tab_gets_ghostty_integration_and_prefill(gs, tmp_path):
    (tmp_path / "res/shell-integration/nushell").mkdir(parents=True)
    env = {"GHOSTTY_RESOURCES_DIR": str(tmp_path / "res"), "XDG_DATA_DIRS": "/usr/share"}
    command = gs.shell_command("/usr/bin/nu", None, ["echo", "a b", "it's"], env)
    assert command[:2] == ["/usr/bin/nu", "--execute"]
    assert command[2].startswith("use ghostty *; ")
    assert env["XDG_DATA_DIRS"] == f"{tmp_path}/res/shell-integration:/usr/share"
    assert env[gs.PREFILL_ENV] == """^echo 'a b' "it's\""""


def test_nushell_resume_cannot_close_the_tab(gs):
    assert gs.shell_command("/usr/bin/nu", "claude --resume abc", None, {}) == [
        "/usr/bin/nu", "--execute", "try { ^claude --resume abc }"]


def test_posix_shell_stays_open_after_resume(gs):
    assert gs.shell_command("/usr/bin/zsh", "claude --resume abc", None, {}) == [
        "/usr/bin/zsh", "-i", "-c", "claude --resume abc; exec /usr/bin/zsh -i"]
    assert gs.shell_command("/usr/bin/zsh", None, ["npm", "run", "dev"], {}) == ["/usr/bin/zsh", "-i"]


def test_missing_directory_falls_back_to_the_nearest_parent_or_home(gs, tmp_path):
    assert gs.existing_dir(str(tmp_path / "gone/deeper")) == str(tmp_path)
    assert gs.existing_dir("/gone/entirely") == str(Path.home())


def _archive(gs, name, snapshot):
    gs.SESSIONS.mkdir(parents=True, exist_ok=True)
    (gs.SESSIONS / name).write_text(json.dumps(snapshot))


def test_auto_restore_claims_the_latest_session_only_once(gs):
    _archive(gs, "20260101-090000.json", {"saved_at": 1, "tabs": [_tab("/old"), _tab("/older")]})
    _archive(gs, "20260102-090000.json", {"saved_at": 2, "tabs": [_tab("/a"), _tab("/b")]})
    path, snapshot = gs.claim_for_auto_restore()
    assert path.name == "20260102-090000.json" and len(snapshot["tabs"]) == 2
    # The tabs it opens start shells of their own, which must not restore again.
    assert gs.claim_for_auto_restore() is None


def test_auto_restore_skips_sessions_already_restored_by_hand(gs):
    _archive(gs, "20260102-090000.json", {"saved_at": 2, "restored": True, "tabs": [_tab("/a"), _tab("/b")]})
    assert gs.claim_for_auto_restore() is None


def test_auto_restore_skips_a_lone_idle_tab(gs):
    _archive(gs, "20260102-090000.json", {"saved_at": 2, "tabs": [_tab("/a")]})
    assert gs.claim_for_auto_restore() is None


def test_auto_restore_keeps_a_lone_tab_that_was_running_something(gs):
    _archive(gs, "20260102-090000.json", {"saved_at": 2, "tabs": [_tab("/a", fg={"argv": ["claude"]})]})
    assert gs.claim_for_auto_restore() is not None
