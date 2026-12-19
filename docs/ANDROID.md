# Building TuneSpark for Android

TuneSpark is a desktop PySide6/Qt app. Getting an APK out of it is a real
port, not a recompile: it means using Qt's own Android deployment tool
(`pyside6-android-deploy`, installed alongside PySide6 — it wraps
[buildozer](https://buildozer.readthedocs.io/) and
[python-for-android](https://python-for-android.readthedocs.io/)), and
working around the handful of things in the code that only make sense on a
Linux desktop.

## What's already been done

* **`main.py`** at the repo root — the tool requires the entry point to be
  named exactly that and to live at the project root. It just calls into
  `tunespark.__main__.main()`, which is still what `python -m tunespark` uses
  on desktop, so nothing about the desktop app changed.
* **`tunespark/dsp.py`** — a pure-numpy fallback for the few `scipy.signal`
  calls (`lfilter`, `fftconvolve`, a 2nd-order `butter`) that TuneSpark's own
  synthesizer uses. scipy has no official Android wheels, and it was the only
  *hard* dependency of the core app (composing, playback, the on-screen piano,
  MIDI play-along) that didn't have one. `synth.py`/`songsynth.py` now import
  real scipy when it's available (desktop — unchanged, still the fast C path)
  and fall back to `dsp.py` automatically when it isn't (Android). See
  `tests/test_dsp.py` for the fallback checked against real scipy on every
  call shape the synth actually uses.
* **`requirements-android.txt`** — the Android build installs from this, not
  `requirements.txt`. It's deliberately a shorter list: see the next section.
* **`.github/workflows/android-apk.yml`** — builds the APK on GitHub's own
  runners (see "Why CI and not locally" below) and uploads it as a workflow
  artifact. Trigger it from the repo's Actions tab ("Run workflow"), or it
  runs on every push to `main` that touches app code.

## What's left out of the APK for now

`onnxruntime`, `opencv-python-headless`, `pypdfium2`, `rapidocr-onnxruntime`
and `tesseract`/`homr` (a subprocess call) have no official Android
builds. TuneSpark already imports every one of them lazily — only inside the
Audio→MIDI / Scan sheet music / Scan chord sheet dialogs, never at app
startup — so their absence doesn't crash anything. It just means those three
import features are desktop-only until (if) Android-compatible builds of
those libraries turn up. Everything else — draw-your-tune composing, chords,
the synth, MP3/MIDI export, MIDI/MusicXML play-along with the on-screen
piano, touch gestures — doesn't depend on any of them.

External MIDI hardware (a USB keyboard) isn't wired up for Android either, on
the basis that it wasn't asked for on mobile — the on-screen piano and touch
input are the mobile input method.

## Why CI, not a local build here

Actually producing an APK needs the Android SDK, NDK, and Qt's own
Android-specific PySide6/shiboken6 wheels, all of which are normally fetched
from `dl.google.com` and `download.qt.io`. The sandboxed environment this was
developed in only has network access to package registries (PyPI, npm) and
GitHub — both of those hosts are blocked — so none of this could actually be
downloaded or exercised there. That's also why the workflow above, not a
`buildozer.spec` run by hand, is the deliverable: GitHub's own runners have
ordinary internet access, so the build can actually happen (and be watched,
and iterated on) there, which it cannot in that sandbox.

**The workflow has now produced a real, signed debug APK** (confirmed end to
end on GitHub Actions: `.github/workflows/android-apk.yml`, run
[50512509297](https://github.com/roymnel-rgb/TUNESPARK/actions/runs/50512509297),
log ends with "Android packaging done! APK
TuneSpark-0.1-arm64-v8a-debug.apk available in the bin directory", uploaded
as the `tunespark-apk` workflow artifact, ~171 MB). Getting there took a few
real, iteratively-diagnosed fixes (each confirmed against an actual CI run's
log, not guessed) along the way, in case the same classes of bug resurface
after a PySide6/buildozer/p4a version bump:

* Qt publishes the Android wheels as flat files, not in a per-version
  subfolder — see the "Fetch the matching ... wheels" step for the exact
  pattern.
* `pyside6-android-deploy` unconditionally wipes `buildozer.spec` and the
  project-local `.buildozer` dir at the start *and* end of every invocation
  (`--init` included) unless `--keep-deployment-files` is passed — so any fix
  that needs to *survive* across invocations can't live in `buildozer.spec`.
  Concretely this means there's no way to carry a `buildozer.spec` edit (like
  `android.skip_update` or `android.accept_sdk_license`) from one step to the
  next; see `scripts/patch_buildozer_build_tools.py`, which instead patches
  the installed `buildozer` package itself — that's the one thing that *does*
  persist for the rest of the job.
* `buildozer==1.6.0` has a real bug: it always installs "the latest"
  build-tools by sorting every version the SDK repo lists (pre-releases
  included), then rebuilds the package id from `str()` of the parsed
  `packaging.version.Version` — which silently drops the hyphen in
  pre-release ids like `38.0.0-rc2` → `38.0.0rc2`, a package id that doesn't
  exist. `scripts/patch_buildozer_build_tools.py` fixes this, and also makes
  it prefer the latest *final* release over a pre-release (pre-releases carry
  their own separate license prompt), and makes it always auto-accept SDK
  license prompts (unattended CI always wants that anyway).
* p4a's `libffi` recipe needs `libltdl-dev` (not just `libtool`) or its
  `autoreconf` fails with `possibly undefined macro: LT_SYS_SYMBOL_USCORE` —
  a [known libffi/autoconf issue](https://github.com/libffi/libffi/issues/210),
  unrelated to anything TuneSpark- or Qt-specific.

If a future run fails somewhere new, the same approach applies: open the
failed step's full log (`gh run view --job=<id> --log`), find the actual
underlying error (the overall `pyside6-android-deploy` process can exit 0
even when the real build failed internally — it only prints the traceback,
it doesn't propagate it — so judge by whether an APK was produced/uploaded,
not by the step's green checkmark), and fix that specific thing.

## Building locally instead

If you'd rather do this on your own machine (Linux or macOS):

```bash
pip install -r requirements-android.txt
pip install "PySide6==6.12.1"   # must match requirements-android.txt
# download the two matching PySide6-*-android-aarch64 .whl files (PySide6
# and shiboken6) by hand from
# https://download.qt.io/official_releases/QtForPython/pyside6/
pyside6-android-deploy --name TuneSpark \
  --wheel-pyside /path/to/PySide6-...-android_aarch64.whl \
  --wheel-shiboken /path/to/shiboken6-...-android_aarch64.whl
```

The first run downloads the Android NDK (r28c) and command-line tools itself
(a few GB) and can take a long time. A `pysidedeploy.spec` file is created on
first run — edit it (package name, version, permissions, icon) and re-run
with `-c pysidedeploy.spec` instead of the wheel flags.

## Known risks nobody has verified yet

* **Touch UI on a real device.** Everything in `tunespark/ui/touch.py` and the
  on-screen piano/multi-touch gestures were tested with Qt's offscreen
  platform and simulated `QTest.touchEvent` calls, never a real touchscreen.
* **Performance of the `dsp.py` fallback on-device.** It's correct (tested
  against scipy for every call shape used), but a few of TuneSpark's filters
  are long IIR recursions done in a plain Python loop rather than scipy's C
  implementation — the worst case (a low-pitched, long, plucked-string note)
  might take a perceptible moment the first time it's played. Unverified on
  real Android hardware.
* **Android permissions/storage.** Saving songs, autosave, and exporting
  MP3/MIDI will need Android's scoped-storage APIs wired up (likely through
  `android_packages`/`android.permissions` in `pysidedeploy.spec`) — not yet
  addressed here.
* **App icon, package name, versionCode** — the `--name TuneSpark` in the
  workflow is a placeholder; `pysidedeploy.spec` has the real fields
  (`android.package_name`, `android.wild_card`, icon paths, etc.) once it's
  generated on a first run.
