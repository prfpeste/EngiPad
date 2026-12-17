"""tools/backup_packages.py: the saved packages, the source, the proof.
Nothing is loaded from the internet here."""
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import backup_packages as backup  # noqa: E402

LOCK = ROOT / "requirements-lock.txt"


def names(packages):
    return {p.split("==")[0].lower() for p in packages}


class TestLockFile:
    def test_contains_everything_of_requirements(self):
        wanted = {line.split("=")[0].split(">")[0].strip().lower()
                  for line in (ROOT / "requirements.txt").read_text().splitlines() if line.strip()}
        for system in backup.PLATFORMS:
            assert wanted | {"pyinstaller", "pip"} <= names(backup.locked_packages(LOCK, system))

    def test_same_coolprop_everywhere(self):
        pinned = [p for p in backup.locked_packages(LOCK, "Linux") if p.startswith("coolprop")]
        assert pinned[0] in (ROOT / "requirements.txt").read_text()
        web = {w["name"]: w["version"] for w in backup.load_packages()["wheels"]}
        assert pinned == [f"coolprop=={web['coolprop']}"]

    def test_packages_only_windows_needs(self):
        # whatever system the backup is made on
        assert {"pefile", "pywin32-ctypes"} <= names(backup.locked_packages(LOCK, "Windows"))
        assert not {"pefile", "pywin32-ctypes", "macholib"} & names(backup.locked_packages(LOCK, "Linux"))

    @pytest.mark.parametrize("line", ["numpy>=2", "numpy", "a==1 ; python_version < '3'", "a==1 --hash=x"])
    def test_a_line_it_cannot_read_is_an_error(self, tmp_path, line):
        (tmp_path / "lock.txt").write_text(line + "\n")
        with pytest.raises(backup.BackupError):
            backup.locked_packages(tmp_path / "lock.txt", "Linux")


def test_build_tools_list():
    tools = json.loads((ROOT / "tools" / "build_tools.json").read_text(encoding="utf-8"))["tools"]
    assert len({t["file"] for t in tools}) == len(tools)
    for tool in tools:
        assert tool["url"].startswith("https://") and "/" not in tool["file"]
        assert tool["sha256"] is None or len(tool["sha256"]) == 64


class TestDownload:
    def test_checked_and_nothing_left_after_a_failure(self, tmp_path):
        source = tmp_path / "a.bin"
        source.write_bytes(b"hello")
        good = backup.sha256(source)
        target = tmp_path / "out" / "b.bin"
        with pytest.raises(backup.BackupError, match="another SHA-256"):
            backup.download(source.as_uri(), target, "0" * 64)
        with pytest.raises(backup.BackupError):
            backup.download((tmp_path / "missing").as_uri(), target)
        assert list(target.parent.iterdir()) == []
        backup.download(source.as_uri(), target, good)
        assert target.read_bytes() == b"hello"


@pytest.fixture
def saved(tmp_path, monkeypatch):
    """A backup without downloads, in a folder with a space and an umlaut."""
    monkeypatch.setattr(backup, "save_wheels", lambda folder, pythons, problems: (folder / "wheels").mkdir(parents=True))
    folder = tmp_path / "externe Platte ä"
    assert backup.save(folder, ("3.13",), web=False, tools=False)
    return folder


class TestFolder:
    def test_check_reports_every_difference(self, saved, capsys):
        assert backup.main(["check", str(saved)]) == 0
        (saved / "README.txt").write_text("changed")
        (saved / "source" / "engipad_source.zip").unlink()
        (saved / "more.txt").write_text("x")
        assert backup.main(["check", str(saved)]) == 1
        out = capsys.readouterr().out
        assert "changed: README.txt" in out and "missing: source/engipad_source.zip" in out and "new: more.txt" in out

    def test_a_damaged_backup_is_not_overwritten(self, saved, capsys):
        (saved / "README.txt").write_text("changed")
        assert backup.main(["save", str(saved), "--no-web", "--no-tools"]) == 1
        assert "damaged" in capsys.readouterr().err

    def test_source(self, saved):
        files = zipfile.ZipFile(saved / "source" / "engipad_source.zip").namelist()
        assert {"engipad/app.py", "engipad/requirements-lock.txt", "engipad/tools/backup_packages.py",
                "engipad/core/engine.py"} <= set(files)
        assert not [f for f in files if "__pycache__" in f or "/.git/" in f or "/web_cache/" in f]

    def test_files_kept_in_the_folder_above(self, tmp_path, monkeypatch):
        project = tmp_path / "EngiPad_1-2-0" / "engipad"
        project.mkdir(parents=True)
        for name in ("app.py", "EngiPad"):                       # the second: result of build.sh
            (project / name).write_text("x")
        above = {"build-appimage.sh", "build-windows.bat", "EngiPad.iss", "run_engipad.sh", "project_state.txt"}
        for name in above | {"EngiPad-x86_64.AppImage"}:
            (project.parent / name).write_text("x")
        monkeypatch.setattr(backup, "PROJECT", project)
        assert set(backup.save_source(tmp_path / "b")) == above
        files = zipfile.ZipFile(tmp_path / "b" / "source" / "engipad_source.zip").namelist()
        assert set(files) == above | {"engipad/app.py"}

    def test_not_inside_the_project(self, capsys):
        assert backup.main(["save", str(ROOT / "backup")]) == 1
        assert "outside the project" in capsys.readouterr().err
        assert not (ROOT / "backup").exists()

    def test_not_a_backup(self, tmp_path, capsys):
        assert backup.main(["check", str(tmp_path)]) == 1
        assert backup.main(["run", str(tmp_path), "--", "true"]) == 1

    def test_missing_files_are_named_with_address_and_place(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(backup, "save_wheels", lambda *a: None)

        def fails(url, target, expected=None):
            raise backup.BackupError(f"{target.name}: no network")

        monkeypatch.setattr(backup, "download", fails)
        assert backup.main(["save", str(tmp_path / "b"), "--no-web"]) == 1
        out = capsys.readouterr().out
        assert "NOT COMPLETE" in out and "by hand: https://www.python.org/" in out


def test_relative_folder(tmp_path, monkeypatch):
    """../../backup-packages/... as in BUILDING.md, through the real save_wheels."""
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(backup.subprocess, "run", fake_run)
    (tmp_path / "a" / "b").mkdir(parents=True)
    monkeypatch.chdir(tmp_path / "a" / "b")
    backup.main(["save", "../../backup ä", "--no-web", "--no-tools", "--python", "3.13"])
    assert calls and (tmp_path / "backup ä" / "wheels").is_dir()
    for command in calls:
        assert (tmp_path / "backup ä" / "wheels").as_uri() in command


class TestRun:
    def test_pip_only_sees_the_backup(self, saved):
        show = "import os,json;print(json.dumps({k:v for k,v in os.environ.items() if k[:4] in ('PIP_','ENGI')}))"
        result = subprocess.run([sys.executable, str(ROOT / "tools" / "backup_packages.py"), "run", str(saved), "--",
                                 sys.executable, "-c", show], capture_output=True, text=True, check=True)
        seen = json.loads(result.stdout)
        assert seen["PIP_NO_INDEX"] == "1"
        for name in ("PIP_FIND_LINKS", "PIP_CONSTRAINT"):      # pip splits these at spaces
            assert seen[name].startswith("file:///") and " " not in seen[name]
        assert seen["ENGIPAD_WEB_CACHE"] == str((saved / "web").resolve())

    def test_tools_for_the_appimage(self, saved):
        assert "ENGIPAD_BUILD_TOOLS" not in backup.offline_environment(saved)
        (saved / "tools").mkdir()
        for name in ("appimagetool-x86_64.AppImage", "runtime-x86_64"):
            (saved / "tools" / name).write_text("x")
        assert backup.offline_environment(saved)["ENGIPAD_BUILD_TOOLS"] == str((saved / "tools").resolve())

    def test_pip_finds_nothing_else(self, saved):
        pytest.importorskip("pip")
        result = subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps", "-d", str(saved / "x"), "markdown"],
                                env=backup.offline_environment(saved), capture_output=True, text=True)
        assert result.returncode and "No matching distribution" in result.stderr

    def test_the_result_of_the_script_is_passed_on(self, saved):
        assert backup.run(saved, [sys.executable, "-c", "raise SystemExit(7)"]) == 7


def test_checksums_of_a_release(tmp_path, capsys):
    for name in ("EngiPad.AppImage", "dist_web.zip"):
        (tmp_path / name).write_bytes(name.encode())
    assert backup.main(["sums", *(str(tmp_path / n) for n in ("dist_web.zip", "EngiPad.AppImage"))]) == 0
    lines = (tmp_path / "SHA256SUMS").read_text().splitlines()
    assert [line.split("  ")[1] for line in lines] == ["EngiPad.AppImage", "dist_web.zip"]
    assert backup.main(["sums", str(tmp_path / "missing.zip")]) == 1


@pytest.mark.skipif(not os.environ.get("ENGIPAD_BACKUP"), reason="ENGIPAD_BACKUP (folder of a backup) not set")
def test_a_real_backup():
    assert backup.main(["test", os.environ["ENGIPAD_BACKUP"]]) == 0
