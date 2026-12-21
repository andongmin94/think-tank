"""No external commands or downloads. Exercise both native distribution formats."""

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _agent_cli as agents
import bootstrap
import research
import scholar


def blocked(*args, **kwargs):
    pytest.fail("unplanned network or executable access")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(agents, "CACHE", tmp_path / ".agent-bin")
    for key in ("USERPROFILE", "LOCALAPPDATA", "HOME"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setattr(agents, "urlopen", blocked)
    monkeypatch.setattr(subprocess, "run", blocked)


def executable(folder, name):
    path = folder / (name + agents.SUFFIX)
    folder.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o755)
    return path


@pytest.mark.parametrize("name", [None, "codex", "claude", "both"])
def test_bootstrap_returns_only_requested_agents_and_python(name, tmp_path, monkeypatch, capsys):
    python = tmp_path / "python"
    monkeypatch.setattr(bootstrap, "prepare", lambda *args: python)
    calls = []

    def resolve(tool):
        calls.append(tool)
        return {"path": str(tmp_path / tool), "version": "1.0.0"}

    monkeypatch.setattr(agents, "prepare_agent", resolve)
    bootstrap.main(["--agent", name] if name else [])
    output = json.loads(capsys.readouterr().out)
    assert output.pop("python") == str(python)
    expected = ["codex", "claude"] if name == "both" else [name] if name else []
    assert calls == expected
    assert list(output.get("agents", {})) == expected
    if not name:
        assert not output


def test_only_probe_safe_path_or_official_install_without_secrets(tmp_path, monkeypatch):
    study = tmp_path / "연구"
    executable(study / "bin", "codex")
    fallback = executable(tmp_path / ".local/bin", "codex")
    first = executable(tmp_path / "Paper Factory/.agent-bin/codex/bin", "codex")
    monkeypatch.setenv("PATH", os.pathsep.join([".", str(study / "bin"), str(first.parent)]))
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    calls = []

    def probe(cmd, **options):
        assert cmd[1:] == ["--version"] and cmd[0] in (first, fallback)
        assert "secret" not in options["env"].values() and Path(options["cwd"]) != study
        calls.append(cmd[0])
        return subprocess.CompletedProcess(cmd, 0, b"codex-cli 1.2.3\n")

    monkeypatch.setattr(subprocess, "run", probe)
    assert agents.prepare_agent("codex", project=study)["path"] == str(first)
    first.unlink()
    (study / "research.json").touch()
    assert agents.prepare_agent("codex")["path"] == str(fallback)
    assert calls == [first, fallback]


def test_offline_collision_and_linked_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(agents, "_candidates", lambda name: [])
    with pytest.raises(ValueError, match="UV_OFFLINE"):
        agents.prepare_agent("codex")
    assert not agents.CACHE.exists()
    owner = agents.CACHE / "codex/keep"
    owner.parent.mkdir(parents=True)
    owner.write_bytes(b"retained")
    monkeypatch.delenv("UV_OFFLINE")
    with pytest.raises(ValueError, match="codex"):
        agents.prepare_agent("codex")
    assert owner.read_bytes() == b"retained"
    if os.name != "nt":
        (agents.CACHE / "claude").symlink_to(tmp_path, target_is_directory=True)
        with pytest.raises(ValueError, match="symlinks"):
            agents.prepare_agent("claude")


def codex_package():
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        archive.addfile(tarfile.TarInfo("codex-package.json"))
        for path in ("bin/codex", "bin/codex-code-mode-host", "codex-path/rg",
                     "codex-resources/codex-command-runner", "codex-resources/codex-windows-sandbox-setup"):
            item = tarfile.TarInfo(path + agents.SUFFIX)
            item.mode = 0o755
            archive.addfile(item)
    return buffer.getvalue()


@pytest.mark.parametrize("name", ["codex", "claude"])
@pytest.mark.parametrize("fault", ["", "checksum", "version", "metadata"])
def test_verified_local_install_and_offline_reuse(monkeypatch, name, fault):
    monkeypatch.setattr(agents, "_candidates", lambda name: [])
    monkeypatch.setattr(agents.platform, "machine", lambda: "x86_64")
    monkeypatch.delenv("UV_OFFLINE")
    binary = name + agents.SUFFIX
    version = "4.1.2"
    data = codex_package() if name == "codex" else b"fake CLI"
    checksum = "0" * 64 if fault == "checksum" else sha256(data).hexdigest()
    if name == "codex":
        system = {"win32": "pc-windows-msvc", "darwin": "apple-darwin", "linux": "unknown-linux-musl"}[sys.platform]
        archive = f"codex-package-x86_64-{system}.tar.gz"
        url = f"{agents.CODEX}/releases/{version}/{archive}"
        item = {"name": archive, "digest": "sha256:" + checksum,
                "browser_download_url": "https://example.org/file" if fault == "metadata" else url}
        responses = {agents.CODEX + "/channels/latest": json.dumps(
            {"tag_name": "rust-v" + version, "assets": [item]}).encode(), url: data}
    else:
        target = sys.platform + "-x64"
        if sys.platform == "linux" and Path("/lib/ld-musl-x86_64.so.1").exists():
            target += "-musl"
        item = {"checksum": checksum, "size": len(data), "binary": "../bad" if fault == "metadata" else binary}
        base = agents.CLAUDE + "/" + version
        responses = {agents.CLAUDE + "/latest": version.encode(),
                     base + "/manifest.json": json.dumps({"platforms": {target: item}}).encode(),
                     f"{base}/{target}/{binary}": data}

    def probe(cmd, **opts):
        assert cmd[1:] == ["--version"] and cmd[0].is_file()
        assert fault not in {"checksum", "metadata"}
        answer = "0.0.1" if fault == "version" else version
        text = f"codex-cli {answer}" if name == "codex" else f"{answer} (Claude Code)"
        return subprocess.CompletedProcess(cmd, 0, text.encode())

    monkeypatch.setattr(agents, "_open", lambda url: BytesIO(responses.pop(url)))
    monkeypatch.setattr(subprocess, "run", probe)
    if fault:
        with pytest.raises(agents.AgentUnavailable):
            agents.prepare_agent(name)
        assert not list(agents.CACHE.glob("*"))
        return
    result = agents.prepare_agent(name)
    assert not responses and result == {"path": str(agents.CACHE / name / "bin" / binary), "version": version}
    if name == "codex":
        assert (agents.CACHE / "codex/codex-path" / ("rg" + agents.SUFFIX)).is_file()
    monkeypatch.setenv("UV_OFFLINE", "1")
    assert agents.prepare_agent(name) == result


def test_scholar_start_verify_and_preflight_do_not_spend_attempts(tmp_path, monkeypatch, capsys):
    project = tmp_path / "question"
    flags = ["--allow-codex", "--allow-search", "--allow-full-text"]
    assert research.main(["init", str(project), "--question", "test"]) == 0
    monkeypatch.setattr(agents, "_candidates", blocked)
    assert scholar.main(["start", str(project), *flags]) == 0
    assert scholar.main(["step", str(project)]) != 0
    assert scholar.main(["verify", str(project)]) == 0
    capsys.readouterr()
    monkeypatch.setattr(agents, "_candidates", lambda name: [])
    assert scholar.main(["step", str(project), *flags]) != 0
    assert "UV_OFFLINE" in capsys.readouterr().err
    cli = executable(tmp_path / "agent path", "codex")
    monkeypatch.setattr(agents, "_candidates", lambda name: [cli])
    monkeypatch.setattr(agents, "_version", lambda path, name: "1.0.0")

    def logged_out(cmd, **options):
        assert cmd == [cli.resolve(), "login", "status"]
        return subprocess.CompletedProcess(cmd, 1, b"private output")

    monkeypatch.setattr(subprocess, "run", logged_out)
    assert scholar.main(["run", str(project), *flags]) != 0
    error = json.loads(capsys.readouterr().err)["error"]
    assert str(cli) in error and "login" in error and "private output" not in error
    state = json.loads((project / "scholar.json").read_bytes())
    assert not state["steps"] and state["codex_requests"] == 0
    monkeypatch.setattr(agents, "_candidates", blocked)
    assert scholar.main(["verify", str(project)]) == 0
