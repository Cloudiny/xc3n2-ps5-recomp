#!/usr/bin/env python3
# ps5-switch-recomp-template — Live PS5 PPSA Title ID collision checker & free-block finder.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate a PS5 Title ID against public PS5 homebrew catalogs before bootstrapping a port.

Checks:
  1. Strict `PPSA#####` format (required by PS5 SceShellUI for Control Center Switcher & Error Dialog icons).
  2. Outside Sony retail range (`PPSA00000`–`PPSA49999`) and boilerplate defaults (`PPSA99999`).
  3. Zero collision in:
     - `darkxex/ps5-homebrew-catalog` (ProsperoStore / prosperostore.net)
     - `recompstore.com` (RecompStore)

Usage:
  python3 scripts/check_title_id.py PPSA89208
  python3 scripts/check_title_id.py --scan-blocks
  python3 scripts/check_title_id.py PPSA89208 --offline
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from dataclasses import dataclass

DARKXEX_APPS_API = "https://api.github.com/repos/darkxex/ps5-homebrew-catalog/contents/apps"
RECOMPSTORE_URL = "https://recompstore.com/"
TITLE_ID_RE = re.compile(r"^PPSA(\d{5})$")
RESERVED_DEFAULTS = frozenset({"PPSA99999", "PPSA00000"})
MIN_HOMEBREW_NUM = 50000
RECOMMENDED_BLOCK_START = 89200


@dataclass(frozen=True)
class CheckResult:
    title_id: str
    ok: bool
    reasons: tuple[str, ...]
    in_darkxex: bool = False
    in_recompstore: bool = False


def _http_get(url: str, timeout: float = 10.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "ps5-switch-recomp-template/check_title_id"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "ignore")


def fetch_catalog_ids(timeout: float = 10.0) -> tuple[set[str], set[str]]:
    """Return `(darkxex_ids, recompstore_ids)` from both public PS5 homebrew registries."""
    darkxex_ids: set[str] = set()
    recomp_ids: set[str] = set()

    items = json.loads(_http_get(DARKXEX_APPS_API, timeout=timeout))
    for item in items:
        name = str(item.get("name", ""))
        if name.endswith(".json"):
            tid = name[:-5].split("-", 1)[0]
            if TITLE_ID_RE.match(tid):
                darkxex_ids.add(tid)

    html = _http_get(RECOMPSTORE_URL, timeout=timeout)
    recomp_ids.update(re.findall(r"PPSA\d{5}", html))
    return darkxex_ids, recomp_ids


def validate_title_id_format(title_id: str) -> list[str]:
    """Offline structural validation of a PS5 homebrew Title ID."""
    errors: list[str] = []
    m = TITLE_ID_RE.match(title_id)
    if not m:
        errors.append(
            f"Invalid Title ID '{title_id}': must match PPSA##### (9 chars). "
            "Non-PPSA prefixes (e.g. XECH/FAKE) break the PS5 Control Center Switcher & Error Dialog icon."
        )
        return errors
    if title_id in RESERVED_DEFAULTS:
        errors.append(f"Title ID '{title_id}' is a rejected boilerplate default.")
    num = int(m.group(1))
    if num < MIN_HOMEBREW_NUM:
        errors.append(
            f"Title ID '{title_id}' is inside Sony's official retail range (PPSA00000..PPSA49999); "
            f"use a clean high homebrew block such as PPSA{RECOMMENDED_BLOCK_START:05d}+."
        )
    return errors


def check_title_id(
    title_id: str,
    *,
    darkxex_ids: set[str] | None = None,
    recomp_ids: set[str] | None = None,
    offline: bool = False,
) -> CheckResult:
    """Validate format + collision status against both public catalogs."""
    reasons = validate_title_id_format(title_id)
    in_dx = False
    in_rc = False
    if not offline:
        if darkxex_ids is None or recomp_ids is None:
            darkxex_ids, recomp_ids = fetch_catalog_ids()
        in_dx = title_id in darkxex_ids
        in_rc = title_id in recomp_ids
        if in_dx:
            reasons.append(f"{title_id} is ALREADY REGISTERED in darkxex/ps5-homebrew-catalog (ProsperoStore).")
        if in_rc:
            reasons.append(f"{title_id} is ALREADY REGISTERED in recompstore.com (RecompStore).")
    return CheckResult(
        title_id=title_id,
        ok=(len(reasons) == 0),
        reasons=tuple(reasons),
        in_darkxex=in_dx,
        in_recompstore=in_rc,
    )


def find_empty_1000_blocks(taken: set[str], start_k: int = 50, end_k: int = 99) -> list[str]:
    """Return all completely empty 1,000-ID blocks `PPSA<kk>000..PPSA<kk>999`."""
    empty: list[str] = []
    for k in range(start_k, end_k + 1):
        prefix = f"PPSA{k:02d}"
        if not any(t.startswith(prefix) for t in taken):
            empty.append(f"{prefix}000..{prefix}999")
    return empty


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate PS5 PPSA Title ID against public homebrew catalogs.")
    ap.add_argument("title_ids", nargs="*", help="One or more PPSA##### Title IDs to validate.")
    ap.add_argument("--offline", action="store_true", help="Format/range check only (skip live catalog lookup).")
    ap.add_argument("--scan-blocks", action="store_true", help="List completely empty PPSA50xxx..PPSA99xxx blocks.")
    args = ap.parse_args(argv)

    if not args.title_ids and not args.scan_blocks:
        ap.error("Provide at least one PPSA##### Title ID or --scan-blocks")

    darkxex_ids: set[str] | None = None
    recomp_ids: set[str] | None = None
    if not args.offline:
        try:
            darkxex_ids, recomp_ids = fetch_catalog_ids()
            print(
                f"[catalog] Loaded {len(darkxex_ids)} IDs from darkxex/ps5-homebrew-catalog "
                f"+ {len(recomp_ids)} IDs from recompstore.com"
            )
        except Exception as exc:
            print(f"[err] Could not query live catalogs: {exc}", file=sys.stderr)
            return 2

    if args.scan_blocks:
        taken = (darkxex_ids or set()) | (recomp_ids or set())
        empty = find_empty_1000_blocks(taken)
        print(f"[blocks] Completely empty 1000-ID blocks ({len(empty)}):")
        for blk in empty:
            print(f"  {blk}")

    rc = 0
    for tid in args.title_ids:
        res = check_title_id(tid.strip().upper(), darkxex_ids=darkxex_ids, recomp_ids=recomp_ids, offline=args.offline)
        if res.ok:
            print(f"[OK] {res.title_id}: FREE & valid for PS5 SceShellUI Switcher + ShadowMountPlus")
        else:
            rc = 1
            for r in res.reasons:
                print(f"[FAIL] {res.title_id}: {r}", file=sys.stderr)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
