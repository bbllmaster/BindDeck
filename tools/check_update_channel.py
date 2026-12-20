#!/usr/bin/env python3
"""Guard: the PC companion app must update from THIS fork's releases.

The updater used to read `github.com/SanX18/BindDeck` (the upstream project),
so a built app offered upstream's firmware/app, which does not contain the
fork's SH1106 / provisioning / remap / multi-device features.

This check reads the production source (it does not re-implement the updater)
and fails when:
  * `GITHUB_REPO` in pc_script/pc_monitor.py is not bbllmaster/BindDeck,
  * `fetch_latest_release()` stops building its URL from that constant, or
  * a stale `SanX18/BindDeck` update URL is still present in the app/release code.

Regression:
    python tools/check_update_channel.py           # fails before the fix, passes after
    python tools/check_update_channel.py --online  # additionally probes the live API
"""
import argparse
import re
import sys
import urllib.error
import urllib.request

REPO_ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
APP_FILE = REPO_ROOT / "pc_script" / "pc_monitor.py"
RELEASE_FILE = REPO_ROOT / "pc_script" / "release.py"
EXPECTED_REPO = "bbllmaster/BindDeck"
EXPECTED_URL = f"https://api.github.com/repos/{EXPECTED_REPO}/releases/latest"


def fail(msg):
    print(f"FAIL: {msg}")
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--online",
        action="store_true",
        help="probe the real releases/latest endpoint (informational only)",
    )
    args = ap.parse_args()

    app_src = APP_FILE.read_text(encoding="utf-8")
    release_src = RELEASE_FILE.read_text(encoding="utf-8") if RELEASE_FILE.exists() else ""

    # 1) The constant the updater and the release helper both use.
    m = re.search(r'^GITHUB_REPO\s*=\s*"([^"]+)"', app_src, re.MULTILINE)
    if not m:
        return fail("GITHUB_REPO not found in pc_script/pc_monitor.py")
    if m.group(1) != EXPECTED_REPO:
        return fail(f"GITHUB_REPO is {m.group(1)!r}, expected {EXPECTED_REPO!r}")

    # 2) The request URL must be derived from that constant, not hardcoded.
    if 'f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"' not in app_src:
        return fail("fetch_latest_release() no longer builds its URL from GITHUB_REPO")

    # 3) No leftover upstream update endpoint in the shipping code.
    for name, src in (("pc_monitor.py", app_src), ("release.py", release_src)):
        if "SanX18/BindDeck" in src and "repos/SanX18/BindDeck" in src:
            return fail(f"stale upstream update URL still present in pc_script/{name}")
        if re.search(r'^GITHUB_REPO\s*=\s*"SanX18/', src, re.MULTILINE):
            return fail(f"stale upstream GITHUB_REPO in pc_script/{name}")

    print(f"OK: update source = {EXPECTED_URL}")

    if args.online:
        req = urllib.request.Request(EXPECTED_URL, headers={"User-Agent": "BindDeck-CI"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                import json

                data = json.loads(resp.read().decode())
            assets = [a.get("name") for a in data.get("assets", [])]
            print(f"OK: live tag={data.get('tag_name')!r} assets={assets}")
        except urllib.error.HTTPError as e:
            # 404 is expected until the first release is published on the fork.
            print(f"NOTE: {EXPECTED_URL} -> HTTP {e.code} (no published release yet)")
        except Exception as e:  # network hiccup: informational, never a failure
            print(f"NOTE: could not reach {EXPECTED_URL}: {e}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
