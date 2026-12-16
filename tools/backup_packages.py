"""Keeps a copy of everything EngiPad is built from, outside the project.

    python tools/backup_packages.py save  FOLDER [--python 3.14] [--zip]
    python tools/backup_packages.py check FOLDER
    python tools/backup_packages.py test  FOLDER
    python tools/backup_packages.py run   FOLDER -- bash build.sh
    python tools/backup_packages.py sums  FILE [FILE ...]

With such a folder EngiPad can be built again when PyPI, npm or jsDelivr
no longer offer these versions.

  save   downloads what is missing into FOLDER. Can be repeated: files that
         are there are kept. If something cannot be downloaded, the tool
         says which file to put where by hand.
  check  compares every file with SHA256SUMS.
  test   the proof: unpacks the saved source into a temporary folder,
         installs the saved packages without the internet and calculates a
         sheet with it.
  run    starts a build script so that pip and the web build take everything
         from FOLDER and nothing from the internet. The script itself needs
         no changes: pip reads PIP_NO_INDEX, PIP_FIND_LINKS and
         PIP_CONSTRAINT from the environment, build-web.sh
         ENGIPAD_WEB_CACHE.
  sums   writes SHA256SUMS next to the files of a release.

The folder:
  wheels/      Python packages for Windows and Linux (requirements-lock.txt)
  web/         the package cache of build-web.sh (tools/web_packages.json)
  tools/       Python, Node.js, Inno Setup, appimagetool (build_tools.json)
  source/      EngiPad itself
  README.txt, SHA256SUMS

Only the standard library and pip are needed. Do not put the folder into
the repository.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import venv
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path.insert(0, str(HERE))

from web_build_lib import BuildError, check_cache, load_packages, sha256  # noqa: E402

SUMS = "SHA256SUMS"
DEFAULT_PYTHONS = ("3.12", "3.13", "3.14")

# What pip calls the systems we build for, and their name in a marker.
PLATFORMS = {
    "Windows": ("win32", ("win_amd64",)),
    "Linux": ("linux", ("manylinux_2_28_x86_64", "manylinux_2_27_x86_64",
                        "manylinux_2_17_x86_64", "manylinux2014_x86_64")),
}

# Not part of the source: environments, builds, caches.
SKIPPED_FOLDERS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "node_modules",
                   "build", "dist", "dist_web", "web_cache", ".tools", "AppDir", "installer"}
SKIPPED_ENDINGS = (".pyc", ".AppImage", ".exe")
# Kept in the folder above engipad/.
FILES_ABOVE = ("build*.sh", "build*.bat", "run*.sh", "EngiPad.iss", "project_state.txt", "*.md", "LICENSE*")


class BackupError(Exception):
    pass


# --- What is needed ---------------------------------------------------------

def locked_packages(lock_file, system):
    """["name==version", ...] of requirements-lock.txt for this system.

    Read here and not by pip: "pip download --platform win_amd64" judges
    "; sys_platform == 'win32'" by the computer it RUNS on, so a backup
    made on Linux would silently lack the packages only Windows needs."""
    packages = []
    for line in Path(lock_file).read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        spec, _, marker = (part.strip() for part in line.partition(";"))
        if not re.fullmatch(r"[A-Za-z0-9._-]+==[A-Za-z0-9.!+_-]+", spec):
            raise BackupError(f"{Path(lock_file).name}: cannot read '{line}'")
        if marker:
            match = re.fullmatch(r"sys_platform == '(\w+)'", marker)
            if not match:
                raise BackupError(f"{Path(lock_file).name}: unknown condition '{marker}'")
            if match.group(1) != PLATFORMS[system][0]:
                continue
        packages.append(spec)
    return packages


def download(url, target, expected=None):
    """One file; nothing is left behind if it fails or is another file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "EngiPad-backup"})
        with urllib.request.urlopen(request, timeout=60) as answer, open(part, "wb") as out:
            shutil.copyfileobj(answer, out)
        if expected and sha256(part) != expected:
            raise BackupError(f"{target.name}: the download has another SHA-256 than expected")
        part.replace(target)
    except OSError as exc:
        raise BackupError(f"{target.name}: {exc}") from exc
    finally:
        part.unlink(missing_ok=True)


# --- save -------------------------------------------------------------------

def save_wheels(folder, pythons, problems):
    wheels = folder / "wheels"
    wheels.mkdir(parents=True, exist_ok=True)
    lock = PROJECT / "requirements-lock.txt"
    for system, (_marker, tags) in PLATFORMS.items():
        for python in pythons:
            print(f"Python packages for {system}, Python {python} ...")
            command = [sys.executable, "-m", "pip", "download", "--quiet", "--disable-pip-version-check",
                       "--no-deps", "--only-binary=:all:", "--python-version", python,
                       "--find-links", wheels.as_uri(), "--dest", str(wheels)]
            for tag in tags:
                command += ["--platform", tag]
            result = subprocess.run(command + locked_packages(lock, system), capture_output=True, text=True)
            if result.returncode:
                lines = [line for line in result.stderr.splitlines() if line.startswith("ERROR")]
                problems.append(f"packages for {system}, Python {python}: {(lines or ['pip failed'])[-1]}")


def save_web(folder, problems):
    """Like build-web.sh, but without npm and curl (works on Windows too)."""
    cache = folder / "web"
    packages = load_packages()
    (cache / "wheels").mkdir(parents=True, exist_ok=True)

    existing = Path(os.environ.get("ENGIPAD_WEB_CACHE") or PROJECT / "web_cache")

    def fetch(relative, expected, url, accepted=()):
        """From the cache of earlier web builds if it is there, else from the net."""
        target = cache / relative
        if target.is_file() and sha256(target) == expected:
            return
        for name in (relative, *accepted):
            if (existing / name).is_file() and sha256(existing / name) == expected:
                shutil.copy2(existing / name, target)
                return
        print(f"  {target.name}")
        try:
            download(url, target, expected)
        except BackupError as exc:
            problems.append(f"{exc}\n      by hand: {url}\n      save as: {target}")

    print("Packages of the web version ...")
    pyodide, binaryen = packages["pyodide"], packages["binaryen"]
    fetch(pyodide["file"], pyodide["sha256"],
          f"https://registry.npmjs.org/pyodide/-/{pyodide['file']}")

    for wheel in packages["wheels"]:
        relative = f"wheels/{wheel['file']}"
        if wheel["source"] == "pyodide":
            url = f"https://cdn.jsdelivr.net/pyodide/v{pyodide['version']}/full/{wheel['file']}"
        else:
            url = _pypi_url(wheel)
        # browsers save the wheels of jsDelivr as .wasm
        fetch(relative, wheel["sha256"], url, accepted=(relative[:-4] + ".wasm",))

    # binaryen: unpacked like "npm install" does it
    target = cache / binaryen["folder"]
    if not (target / "package.json").is_file():
        version = binaryen["version"]
        name = f"binaryen-{version}.tgz"
        print(f"  {name}")
        try:
            with tempfile.TemporaryDirectory() as temp:
                archive = Path(temp) / name
                download(f"https://registry.npmjs.org/binaryen/-/{name}", archive, binaryen["sha256"])
                with tarfile.open(archive) as tar:
                    tar.extractall(temp, filter="data")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(Path(temp) / "package", target)
        except BackupError as exc:
            problems.append(str(exc))

    try:
        check_cache(str(cache), packages)
    except BuildError as exc:
        if not problems:
            problems.append(str(exc))


def _pypi_url(wheel):
    """Address of a file on PyPI by its checksum, from the JSON API."""
    api = f"https://pypi.org/pypi/{wheel['name']}/{wheel['version']}/json"
    try:
        with urllib.request.urlopen(api, timeout=60) as answer:
            for entry in json.load(answer)["urls"]:
                if entry["filename"] == wheel["file"]:
                    return entry["url"]
    except OSError:
        pass
    return f"https://pypi.org/project/{wheel['name']}/{wheel['version']}/#files"


def save_tools(folder, problems):
    print("Programs (Python, Node.js, Inno Setup, appimagetool) ...")
    with open(HERE / "build_tools.json", encoding="utf-8") as f:
        tools = json.load(f)["tools"]
    for tool in tools:
        target = folder / "tools" / tool["file"]
        if target.is_file() and (not tool["sha256"] or sha256(target) == tool["sha256"]):
            continue
        print(f"  {tool['file']}")
        try:
            download(tool["url"], target, tool["sha256"])
        except BackupError as exc:
            problems.append(f"{exc}\n      by hand: {tool['url']}\n      save as: {target}")


def save_source(folder):
    """engipad_source.zip: the project as engipad/, next to it the build
    files that are kept in the folder above."""
    print("Source of EngiPad ...")
    target = folder / "source" / "engipad_source.zip"
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for base, folders, files in os.walk(PROJECT):
            folders[:] = sorted(f for f in folders if f not in SKIPPED_FOLDERS
                                and (Path(base) / f).resolve() != folder.resolve())
            for name in sorted(files):
                path = Path(base) / name
                # PROJECT/EngiPad is the program build.sh leaves there
                if not name.endswith(SKIPPED_ENDINGS) and path != PROJECT / "EngiPad":
                    archive.write(path, Path("engipad") / path.relative_to(PROJECT))
        above = sorted({p for pattern in FILES_ABOVE for p in PROJECT.parent.glob(pattern) if p.is_file()})
        for path in above:
            archive.write(path, path.name)
    return [path.name for path in above]


README = """EngiPad {version}: everything it is built from
Saved on {date} for Python {pythons} on Windows and Linux (x86-64).

wheels/   Python packages        web/     packages of the web version
tools/    programs for building  source/  EngiPad itself

Building from this folder, without PyPI, npm and jsDelivr:

  1. Install Python from tools/. Windows: python-...-amd64.exe. Linux: unpack
     cpython-...tar.gz and use python/bin/python3 (or the Python of the system,
     if it is one of the versions above).
     For the web version also Node.js, for the Windows installer Inno Setup.
  2. Unpack source/engipad_source.zip.
  3. In the folder engipad:
       python tools/backup_packages.py check FOLDER
       python tools/backup_packages.py test  FOLDER
       python tools/backup_packages.py run   FOLDER -- bash build.sh
     (FOLDER is this folder; build-web.sh and the other build scripts work
     the same way, e.g. "-- bash ../build-appimage.sh"; on Windows
     "-- ..\\build-windows.bat".)

Without the tool:  pip install --no-index --find-links FOLDER/wheels \\
                       -r requirements.txt -c requirements-lock.txt
"""


def _version():
    text = (PROJECT / "templates" / "base.html").read_text(encoding="utf-8")
    match = re.search(r"<dt>Version</dt><dd>([^<]+)</dd>", text)
    return match.group(1) if match else "?"


def save(folder, pythons, web=True, tools=True, as_zip=False):
    if folder.resolve() == PROJECT or PROJECT in folder.resolve().parents:
        raise BackupError("FOLDER must be outside the project, e.g. on an external disk.")
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / SUMS).is_file():
        damaged = [line for line in compare(folder) if not line.startswith("new:")]
        if damaged:
            raise BackupError("The folder already holds a backup, and it is damaged:\n  "
                              + "\n  ".join(damaged) + "\nUse another folder.")

    problems = []
    save_wheels(folder, pythons, problems)
    if web:
        save_web(folder, problems)
    if tools:
        save_tools(folder, problems)
    above = save_source(folder)
    print("  from the folder above: " + (", ".join(above) or "nothing found"))
    for name in ("build-appimage.sh", "build-windows.bat", "EngiPad.iss"):
        if name not in above and not (PROJECT / name).is_file():
            print(f"  Note: {name} was not found, it is not in the backup.")

    (folder / "README.txt").write_text(
        README.format(version=_version(), date=datetime.date.today(), pythons=" and ".join(pythons)),
        encoding="utf-8")
    write_sums(folder)

    if problems:
        print("\nNOT COMPLETE:")
        for problem in problems:
            print(f"  - {problem}")
        print("Put these files into the folder or repeat the command later.")
        return False
    size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    print(f"\nComplete: {folder} ({size / 1e6:.0f} MB)")
    if as_zip:
        archive = shutil.make_archive(str(folder), "zip", folder.parent, folder.name)
        print(f"ZIP: {archive}")
    print(f'Now prove it: python tools/backup_packages.py test "{folder}"')
    return True


# --- check ------------------------------------------------------------------

def _files(folder):
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.name != SUMS)


def write_sums(folder):
    lines = [f"{sha256(p)}  {p.relative_to(folder).as_posix()}\n" for p in _files(folder)]
    (folder / SUMS).write_text("".join(lines), encoding="utf-8", newline="\n")


def compare(folder):
    """What differs from SHA256SUMS: ["missing: ...", "changed: ...", "new: ..."]"""
    try:
        text = (folder / SUMS).read_text(encoding="utf-8")
    except OSError:
        raise BackupError(f"{folder} holds no {SUMS}; is it a backup?")
    expected = dict(reversed(line.split("  ", 1)) for line in text.splitlines())
    there = {p.relative_to(folder).as_posix(): p for p in _files(folder)}
    result = [f"missing: {name}" for name in expected if name not in there]
    result += [f"changed: {name}" for name, value in expected.items()
               if name in there and sha256(there[name]) != value]
    return result + [f"new: {name}" for name in there if name not in expected]


# --- run, test --------------------------------------------------------------

def offline_environment(folder):
    """Variables that keep pip and the web build away from the internet.
    As addresses (file://...%20...): pip splits these values at spaces."""
    environment = dict(os.environ)
    environment.update(
        PIP_NO_INDEX="1",
        PIP_FIND_LINKS=(folder / "wheels").resolve().as_uri(),
        PIP_CONSTRAINT=(PROJECT / "requirements-lock.txt").resolve().as_uri(),
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        ENGIPAD_WEB_CACHE=str((folder / "web").resolve()),
    )
    tools = (folder / "tools").resolve()       # for build-appimage.sh
    if (tools / "appimagetool-x86_64.AppImage").is_file() and (tools / "runtime-x86_64").is_file():
        environment["ENGIPAD_BUILD_TOOLS"] = str(tools)
    return environment


def run(folder, command):
    if not (folder / "wheels").is_dir():
        raise BackupError(f"{folder} holds no wheels/; is it a backup?")
    if not command:
        raise BackupError("What should run? Example: ... run FOLDER -- bash build.sh")
    # .bat files need the shell
    return subprocess.run(subprocess.list2cmdline(command) if os.name == "nt" else command,
                          shell=os.name == "nt", env=offline_environment(folder)).returncode


_PROBE = """
import sys
sys.path.insert(0, ".")
from core.workbook import evaluate_workbook
import app, PyInstaller, CoolProp
sheet = "r = prop(rho, T, 20'degC, p, 1'bar, Water)\\nplot(x^2, x, 0, 1)\\nplot_xy(vec(1, 2), vec(3, 4))"
items = [item for block in evaluate_workbook(sheet, 1e-4)["results"] for item in block]
assert "998.2" in items[0]["content"], items[0]
assert [item["type"] for item in items[1:]] == ["plot", "plot"], items
print("calculates; CoolProp", CoolProp.__version__, "- PyInstaller", PyInstaller.__version__)
"""


def test(folder):
    print("Checksums ...")
    differences = compare(folder)
    if differences:
        raise BackupError("The backup is not as it was saved:\n  " + "\n  ".join(differences))
    with tempfile.TemporaryDirectory(prefix="engipad_test_") as temp:
        temp = Path(temp)
        with zipfile.ZipFile(folder / "source" / "engipad_source.zip") as archive:
            archive.extractall(temp)
        project = temp / "engipad"
        print(f"New environment with Python {sys.version.split()[0]}, only from the backup ...")
        venv.create(temp / "venv", with_pip=True)
        python = temp / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        environment = offline_environment(folder)
        environment["PIP_CONSTRAINT"] = (project / "requirements-lock.txt").as_uri()
        install = [str(python), "-m", "pip", "install", "--quiet", "-r", "requirements.txt", "pyinstaller"]
        if subprocess.run(install, cwd=project, env=environment).returncode:
            raise BackupError("The packages could not be installed from the backup "
                              f"(saved for this Python version, {sys.version_info[0]}.{sys.version_info[1]}?).")
        if subprocess.run([str(python), "-c", _PROBE], cwd=project, env=environment).returncode:
            raise BackupError("EngiPad from the backup does not calculate.")
    if (folder / "web").is_dir():
        try:
            check_cache(str(folder / "web"), load_packages())
        except BuildError as exc:
            raise BackupError(str(exc))
        print("Packages of the web version complete.")
    print("The backup works.")


# --- sums -------------------------------------------------------------------

def release_sums(files):
    """SHA256SUMS for the files of a release (sha256sum -c SHA256SUMS)."""
    files = [Path(f) for f in files]
    folders = {f.resolve().parent for f in files}
    if len(folders) != 1:
        raise BackupError("The files of a release must be in one folder.")
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        raise BackupError("not found: " + ", ".join(missing))
    target = folders.pop() / SUMS
    text = "".join(f"{sha256(f)}  {f.name}\n" for f in sorted(files, key=lambda f: f.name))
    target.write_text(text, encoding="utf-8", newline="\n")
    print(text + f"-> {target}")


def full_path(text):
    """Folders may be given relative to the current one (../../backup)."""
    return Path(text).expanduser().resolve()


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("save", "check", "test", "run"):
        sub = commands.add_parser(name)
        sub.add_argument("folder", type=full_path)
        if name == "save":
            sub.add_argument("--python", action="append", metavar="3.13",
                             help=f"Python version to save packages for (default: {', '.join(DEFAULT_PYTHONS)})")
            sub.add_argument("--no-web", action="store_true", help="without the packages of the web version")
            sub.add_argument("--no-tools", action="store_true", help="without Python, Node.js, ...")
            sub.add_argument("--zip", action="store_true", help="also pack the folder into a ZIP file")
        if name == "run":
            sub.add_argument("script", nargs=argparse.REMAINDER)
    commands.add_parser("sums").add_argument("files", nargs="+")
    options = parser.parse_args(arguments)

    try:
        if options.command == "save":
            done = save(options.folder, tuple(options.python or DEFAULT_PYTHONS),
                        web=not options.no_web, tools=not options.no_tools, as_zip=options.zip)
            return 0 if done else 1
        if options.command == "check":
            differences = compare(options.folder)
            print("\n".join(differences) or "Every file is as it was saved.")
            return 1 if differences else 0
        if options.command == "test":
            test(options.folder)
        if options.command == "run":
            script = options.script[1:] if options.script[:1] == ["--"] else options.script
            return run(options.folder, script)
        if options.command == "sums":
            release_sums(options.files)
    except BackupError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
