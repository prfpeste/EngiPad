# Building a standalone binary

Ready-made downloads are linked in the [README](README.md#download). This page is for building them yourself with [PyInstaller](https://pyinstaller.org). All commands are run from the project root unless noted.

## Linux / macOS: single executable

```bash
./build.sh
```

Creates a virtual environment, installs `pyinstaller` and the runtime requirements, runs PyInstaller, and leaves a single `EngiPad` executable in the project root.

## Linux: AppImage

Run in the folder above the project folder `engipad/`:

```bash
./build-appimage.sh
```

Builds `EngiPad-x86_64.AppImage` (about 51 MB). On first start it adds a menu entry and icon for the current user (disable with `ENGIPAD_NO_INTEGRATION=1`). An AppImage runs on the system it was built on and newer ones (glibc), so build on the oldest system you want to support.

## Windows: executable and installer

Run in the folder above the project folder `engipad\`, where `EngiPad.iss` is too:

```bat
build-windows.bat console
```

Builds `dist\EngiPad\EngiPad.exe` with icon. Use the argument `console` for the first run so errors are visible; without it the exe has no console window. If [Inno Setup 6](https://jrsoftware.org/isinfo.php) is installed, `EngiPad.iss` is compiled too and produces `installer\EngiPad-Setup.exe` (per-user installation, no admin rights required). The version number is set in `EngiPad.iss` (`AppVersion`) and in `templates/base.html` – change both for a new release. The files are not code-signed, so Windows SmartScreen shows "unknown publisher".

**Distribute the installer (`EngiPad-Setup.exe`) or the complete `dist\EngiPad` folder, never `EngiPad.exe` alone.** The build is a folder build: the exe needs the `_internal` folder next to it (it contains `python3xx.dll`). A bare exe fails with "Failed to load Python DLL". Antivirus or AppLocker rules can cause the same message; then check whether `_internal\python3xx.dll` still exists.

## Manual build

The build must bundle `templates/` and `static/`, otherwise the UI is unstyled or missing. `static/vendor/` (MathJax and the fonts, about 2 MB) is part of `static/` and is bundled with it automatically; the built program then works without an internet connection.

```bash
pip install pyinstaller
```

Linux / macOS:

```bash
pyinstaller --name EngiPad --onefile \
  --add-data "templates:templates" \
  --add-data "static:static" \
  run.py
```

Windows (separator in `--add-data` is `;`):

```bat
pyinstaller ^
  --name EngiPad ^
  --onefile ^
  --add-data "templates;templates" ^
  --add-data "static;static" ^
  run.py
```

The result is in `dist/` (`dist/EngiPad` or `dist\EngiPad.exe`).

## CoolProp

`requirements.txt` contains `coolprop==7.2.0`, so all build scripts install and bundle it without further options (PyInstaller picks the module up by itself). It adds about 25 MB to the unpacked program and about 8 MB to a compressed download. The version is pinned on purpose: it is the one the web version uses, so all variants calculate with the same CoolProp, and there are packages for Python 3.12 to 3.14 on Windows and Linux. Loading takes about 0.7 s (CoolProp 8.x: about 2 s), and the library is loaded for every calculation that uses `prop`, `haprop` or a state diagram. Check that a wheel of this version exists for the Python version you build with (`pip download coolprop==7.2.0 --no-deps`); if not, build with a Python version that has one.

## Updating the bundled MathJax and fonts

`static/vendor/` holds the files the page would otherwise load from a CDN:

- `mathjax/`: from the npm package `mathjax@3` (folder `es5`): `tex-chtml.js`, `input/tex/extensions/html.js`, `textmacros.js`, `unicode.js` and the folder `output/chtml/fonts/woff-v2/`. Keep the folder structure, MathJax looks for extensions and fonts relative to `tex-chtml.js`.
- `fonts/`: the `woff2` files of the subsets latin, latin-ext and greek from the npm packages `@fontsource/inter` (weights 400, 500, 600) and `@fontsource/jetbrains-mono` (400, 500), plus `fonts.css` with the matching `@font-face` rules.

`tests/test_offline_assets.py` checks that the files are complete and that the page loads nothing from another host.

## Exact versions

`requirements.txt` says what EngiPad needs, `requirements-lock.txt` lists the exact versions it was built and tested with, for Windows and Linux, including PyInstaller. Use it as a constraint so that a build next year takes the same packages as today:

```bash
pip install -r requirements.txt pyinstaller -c requirements-lock.txt
```

All build scripts do this. Python **3.12, 3.13 or 3.14** is needed; there is no CoolProp 7.2.0 for Python 3.15. If `python3` is another version, choose one: `PYTHON=python3.13 ./build.sh`. On Linux 3.12 or 3.13 is the better choice: with 3.14 every calculation takes about 0.25 s longer, because Python starts processes differently there.

## Keeping a copy of all packages

PyPI, npm and jsDelivr do not promise to offer a version forever. `tools/backup_packages.py` saves everything EngiPad is built from into a folder outside the project, for example on an external disk (about 800 MB):

```bash
python3 tools/backup_packages.py save  /media/disk/engipad_packages_2026-12-16
python3 tools/backup_packages.py check /media/disk/engipad_packages_2026-12-16
python3 tools/backup_packages.py test  /media/disk/engipad_packages_2026-12-16
```

- `save` downloads the Python packages for **both** Windows and Linux (whatever system it runs on), the packages of the web version, Python, Node.js, Inno Setup and appimagetool, and adds the source of EngiPad. It can be repeated; only what is missing is loaded. If a file cannot be downloaded, it names the address and the place to put it by hand. `--zip` also packs the folder.
- `check` compares every file with `SHA256SUMS`.
- `test` is the proof: a new environment is installed from the folder alone and EngiPad calculates a sheet in it. Run it once on Linux and once on Windows.

**Building from the copy.** `run` starts a build script that then takes all packages from the folder and none from the internet. The script needs no changes:

```bash
python3 tools/backup_packages.py run /media/disk/engipad_packages_2026-12-16 -- bash build.sh
python3 tools/backup_packages.py run /media/disk/engipad_packages_2026-12-16 -- bash ../build-appimage.sh
```

On Windows: `python tools\backup_packages.py run D:\engipad_packages_2026-12-16 -- ..\build-windows.bat`. Python, Node.js and Inno Setup from `tools/` have to be installed by hand; `build-appimage.sh` takes appimagetool from there by itself.

**Checksums of a release.** `python3 tools/backup_packages.py sums EngiPad.AppImage EngiPad-Setup.exe dist_web.zip` writes `SHA256SUMS` next to the files; publish it with them. Users check their download with `sha256sum -c SHA256SUMS`.

The saved versions are listed in `requirements-lock.txt`, `tools/web_packages.json` and `tools/build_tools.json`. After changing one of them, run the tests and make a new copy.

## Tests and the AI test bench

The tests and the AI test bench need a few more packages (`requirements-dev.txt`) and, for the browser tests, the Chromium browser of Playwright. On Debian and Ubuntu the system Python refuses `pip install` ("externally-managed-environment"); use a virtual environment in the project folder instead (`.venv/` is not part of the repository):

```bash
python3 -m venv .venv                  # Debian/Ubuntu: sudo apt install python3-venv first if needed
source .venv/bin/activate              # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m playwright install chromium  # about 150 MB, into the user folder
```

If Chromium then reports missing system libraries: `sudo .venv/bin/python -m playwright install-deps chromium`. In every new terminal activate the environment again (`source .venv/bin/activate`); `deactivate` leaves it.

**Tests:** `python -m pytest` (main version), `python -m pytest exam/tests` (exam version). Without Playwright the browser tests are skipped.

**AI test bench:** `tools/ai_benchmark.py` lets the AI assistant solve exercises in the real EngiPad and compares its results with the known solutions. It uses the connection set up in EngiPad (AI assistant → Connection); the costs go to that account.

```bash
python tools/ai_benchmark.py                              # all tasks
python tools/ai_benchmark.py --only TD-2.4,WÜ-6.1         # some of them
python tools/ai_benchmark.py --model model-a,model-b --runs 3
python tools/ai_benchmark.py --reference my_reference.md  # another version of static/ai/reference.md
python tools/ai_benchmark.py --headed                     # watch the browser
```

The tasks are in `tools/ai_benchmark/tasks.md` (not in the repository; the format is described in `tasks_example.md`, which can be run with `--tasks tools/ai_benchmark/tasks_example.md`). The results go to `ai_benchmark_results/<time>/`: `report.html`, `results.csv` and per task the AI's sheets and the chat. If the provider does not answer (429 limit per minute, 503 overloaded), the task starts again after a pause, three times at most; a task that is still not answered counts as "not reached", neither right nor wrong.
