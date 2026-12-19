#!/usr/bin/env python3
"""Patch installed buildozer (tested against 1.6.0) to fix a real upstream bug
that breaks Android builds whenever the SDK repo's newest listed build-tools
happens to be a pre-release (true as of this writing: 38.0.0 only has
rc1/rc2, no final release).

Why this exists
----------------
buildozer.targets.android.TargetAndroid._install_android_packages always
auto-selects "the latest" build-tools version by sorting every version the
SDK repo lists (pre-releases included) with packaging.version, then
reinstalls that choice as an f-string around the parsed Version object:

    latest_v_build_tools = sorted(available_v_build_tools)[-1]
    self._android_update_sdk(f"build-tools;{latest_v_build_tools}")

str(Version("38.0.0-rc2")) normalizes to "38.0.0rc2" -- packaging.version
silently drops the hyphen that separates the release segment from the
pre-release segment. "build-tools;38.0.0rc2" is not a real package id in
Google's SDK repo (the real one is "build-tools;38.0.0-rc2"), so
`sdkmanager --install` fails outright and the whole build fails with it.
There is no buildozer.spec key to pin/override "latest" directly.

Separately: even once the id is built correctly, "the latest" can still be a
pre-release (e.g. 38.0.0-rc2, with no final 38.0.0 release yet). Pre-release
SDK packages carry their own separate Google license that our non-interactive
`yes | sdkmanager ...` doesn't accept (confirmed by a CI run that got past
the id-mangling bug, then failed with "Skipping following packages as the
license is not accepted: Android SDK Build-Tools 38-rc2" followed by "Aidl
not found"). Rather than teach the workflow to accept yet another license
text non-interactively, this patch makes buildozer prefer the latest *final*
release and only fall back to a pre-release if no final release is listed at
all -- which is both more correct for a CI build and avoids the preview
license entirely in the common case.

Separately again: even picking a final release, sdkmanager still prompts to
accept that package's license, and buildozer only auto-answers those prompts
(piping "y" via pexpect) when `android.accept_sdk_license` is set True in
buildozer.spec -- which defaults False and, like android.skip_update above,
can't be made to stick in buildozer.spec across invocations. Confirmed by a
CI run that got a real final build-tools version this time, and failed
anyway with "Accept? (y/N): Skipping following packages as the license is
not accepted" for the plain android-sdk-license itself. Patches
_android_update_sdk to always auto-accept, which is what every unattended CI
build wants anyway.

This script finds the installed buildozer package and patches three methods
in targets/android.py:
  - _android_list_build_tools_versions: also keeps each version's original,
    un-mangled string alongside the parsed Version used for sorting.
  - _install_android_packages: installs using that original string instead
    of str(latest_v_build_tools), preserving the hyphen -- and picks the
    latest non-prerelease version when one is available.
  - _android_update_sdk: always auto-accepts SDK license prompts, instead of
    only when a buildozer.spec setting (that can't survive across
    pyside6-android-deploy invocations) says to.

It's idempotent (safe to run more than once) and fails loudly (non-zero
exit, ::error:: annotation) if buildozer's source no longer matches what it
expects to patch, rather than silently doing nothing -- so a CI run will
tell us plainly if a buildozer upgrade needs this script revisited, instead
of quietly reintroducing the bug it's meant to prevent. See docs/ANDROID.md
for the full story.
"""
from __future__ import annotations

import sys


def main() -> int:
    try:
        import buildozer.targets.android as android_mod
    except ImportError:
        print("::error::buildozer isn't installed -- nothing to patch "
              "(this script must run after pyside6-android-deploy has "
              "installed it).", file=sys.stderr)
        return 1

    path = android_mod.__file__
    with open(path, encoding="utf-8") as f:
        src = f.read()

    old_list_fn = '''    def _android_list_build_tools_versions(self):
        available_packages = self._sdkmanager('--list')

        lines = available_packages[0].split('\\n')

        build_tools_versions = []

        for line in lines:
            if not line.strip().startswith('build-tools;'):
                continue
            package_name = line.strip().split(' ')[0]
            assert package_name.count(';') == 1, (
                'could not parse package "{}"'.format(package_name))
            version = package_name.split(';')[1]

            build_tools_versions.append(parse(version))

        return build_tools_versions'''

    new_list_fn = '''    def _android_list_build_tools_versions(self):
        available_packages = self._sdkmanager('--list')

        lines = available_packages[0].split('\\n')

        build_tools_versions = []

        for line in lines:
            if not line.strip().startswith('build-tools;'):
                continue
            package_name = line.strip().split(' ')[0]
            assert package_name.count(';') == 1, (
                'could not parse package "{}"'.format(package_name))
            version = package_name.split(';')[1]

            # Patched (see scripts/patch_buildozer_build_tools.py): keep the
            # original version string too, since str(parse(version)) can
            # silently mangle it (e.g. drops the hyphen in pre-release ids
            # like "38.0.0-rc2"), producing a package id the SDK repo
            # doesn't actually have.
            parsed = parse(version)
            parsed._patched_raw_build_tools_string = version
            build_tools_versions.append(parsed)

        return build_tools_versions'''

    old_install = '''        latest_v_build_tools = sorted(available_v_build_tools)[-1]
        if latest_v_build_tools > installed_v_build_tools:
            if not skip_upd:
                self._android_update_sdk(f"build-tools;{latest_v_build_tools}")
                installed_v_build_tools = latest_v_build_tools'''

    new_install = '''        # Patched (see scripts/patch_buildozer_build_tools.py): prefer the
        # latest *final* release over a pre-release (pre-releases carry
        # their own separate license that non-interactive installs can't
        # accept), falling back to pre-releases only if no final release is
        # listed at all.
        _final_build_tools = [v for v in available_v_build_tools if not v.is_prerelease]
        _build_tools_candidates = _final_build_tools or available_v_build_tools
        latest_v_build_tools = sorted(_build_tools_candidates)[-1]
        if latest_v_build_tools > installed_v_build_tools:
            if not skip_upd:
                # Patched (see scripts/patch_buildozer_build_tools.py): use
                # the SDK repo's own version string (preserved by the
                # patched _android_list_build_tools_versions above) instead
                # of str(latest_v_build_tools), which can mangle pre-release
                # ids and request a package id that doesn't exist.
                raw = getattr(latest_v_build_tools,
                              "_patched_raw_build_tools_string",
                              str(latest_v_build_tools))
                self._android_update_sdk(f"build-tools;{raw}")
                installed_v_build_tools = latest_v_build_tools'''

    old_accept = '''    def _android_update_sdk(self, *sdkmanager_commands):
        """Update the tools and package-tools if possible"""
        auto_accept_license = self.buildozer.config.getbooldefault(
            'app', 'android.accept_sdk_license', False)'''

    new_accept = '''    def _android_update_sdk(self, *sdkmanager_commands):
        """Update the tools and package-tools if possible"""
        # Patched (see scripts/patch_buildozer_build_tools.py): always
        # auto-accept SDK license prompts. The original gated this on a
        # buildozer.spec setting, but buildozer.spec can't be made to carry
        # a setting across separate pyside6-android-deploy invocations (see
        # the other patches in this file for why), and an unattended CI
        # build always wants licenses auto-accepted anyway.
        auto_accept_license = True'''

    changed = False

    if old_list_fn in src:
        src = src.replace(old_list_fn, new_list_fn)
        changed = True
    elif "_patched_raw_build_tools_string" in src:
        print("[patch] _android_list_build_tools_versions already patched, skipping")
    else:
        print("::error::_android_list_build_tools_versions in "
              f"{path} didn't match the expected source -- buildozer's "
              "internals may have changed. See docs/ANDROID.md.", file=sys.stderr)
        return 1

    if old_install in src:
        src = src.replace(old_install, new_install)
        changed = True
    elif "_final_build_tools = [v for v in available_v_build_tools if not v.is_prerelease]" in src:
        print("[patch] _install_android_packages already patched, skipping")
    else:
        print("::error::_install_android_packages's build-tools block in "
              f"{path} didn't match the expected source -- buildozer's "
              "internals may have changed. See docs/ANDROID.md.", file=sys.stderr)
        return 1

    if old_accept in src:
        src = src.replace(old_accept, new_accept)
        changed = True
    elif "# Patched (see scripts/patch_buildozer_build_tools.py): always" in src:
        print("[patch] _android_update_sdk already patched, skipping")
    else:
        print("::error::_android_update_sdk in "
              f"{path} didn't match the expected source -- buildozer's "
              "internals may have changed. See docs/ANDROID.md.", file=sys.stderr)
        return 1

    if changed:
        with open(path, "w", encoding="utf-8") as f:
            f.write(src)
        print(f"[patch] Patched {path}")
    else:
        print(f"[patch] {path} was already fully patched, nothing to do")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
