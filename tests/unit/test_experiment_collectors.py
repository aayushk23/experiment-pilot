from __future__ import annotations

import sys
import types
from pathlib import Path

if "agent" not in sys.modules:
    package = types.ModuleType("agent")
    package.__path__ = [str(Path(__file__).resolve().parents[2] / "agent")]
    sys.modules["agent"] = package

from agent.experiments import collectors


def test_git_collector_resolves_upstream_only_remote(
    monkeypatch,
    tmp_path: Path,
) -> None:
    calls: list[tuple[str, ...]] = []

    def fake_git(arguments, cwd, *, allow_empty=False):
        del cwd
        calls.append(tuple(arguments))
        responses = {
            ("rev-parse", "--show-toplevel"): str(tmp_path),
            ("rev-parse", "HEAD"): "a" * 40,
            ("symbolic-ref", "--quiet", "--short", "HEAD"): "feature/test",
            ("status", "--porcelain", "--untracked-files=normal"): ""
            if allow_empty
            else None,
            (
                "rev-parse",
                "--abbrev-ref",
                "--symbolic-full-name",
                "@{upstream}",
            ): "upstream/feature/test",
            (
                "remote",
                "get-url",
                "upstream",
            ): "https://user:secret@example.com/repo.git?token=x",
        }
        return responses.get(tuple(arguments))

    monkeypatch.setattr(collectors.shutil, "which", lambda _: "git")
    monkeypatch.setattr(collectors, "_git", fake_git)

    provenance = collectors.collect_git_provenance(tmp_path)

    assert provenance.repository_url == "https://example.com/repo.git"
    assert provenance.dirty is False
    assert ("remote", "get-url", "upstream") in calls
    assert ("remote", "get-url", "origin") not in calls
