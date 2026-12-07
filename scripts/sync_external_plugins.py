#!/usr/bin/env python3
"""Sync external CloudStream plugin metadata in plugins.json from upstream repos."""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

OWN_REPO_PREFIX = "https://raw.githubusercontent.com/the7Machine/NetBox/"
RAW_GH_PATTERN = re.compile(
    r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/(?:refs/heads/)?([^/]+)/.+\.cs3(?:\?.*)?$"
)

SYNC_FIELDS = (
    "iconUrl",
    "apiVersion",
    "repositoryUrl",
    "fileSize",
    "status",
    "language",
    "authors",
    "tvTypes",
    "version",
    "internalName",
    "description",
    "url",
    "name",
    "fileHash",
)


def derive_upstream_manifest_url(plugin_url: str) -> str | None:
    if not plugin_url or plugin_url.startswith(OWN_REPO_PREFIX):
        return None
    match = RAW_GH_PATTERN.match(plugin_url)
    if not match:
        return None
    owner, repo, branch = match.groups()
    return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/plugins.json"


def fetch_json(url: str) -> Any:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "NetBox-Plugin-Sync/1.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    plugins_path = repo_root / "plugins.json"

    with plugins_path.open("r", encoding="utf-8") as f:
        plugins: list[dict[str, Any]] = json.load(f)

    manifest_cache: dict[str, list[dict[str, Any]] | None] = {}
    updates: list[str] = []
    changed = False

    for idx, entry in enumerate(plugins):
        plugin_url = entry.get("url", "")
        manifest_url = derive_upstream_manifest_url(plugin_url)
        if not manifest_url:
            continue

        if manifest_url not in manifest_cache:
            try:
                data = fetch_json(manifest_url)
                manifest_cache[manifest_url] = data if isinstance(data, list) else None
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                print(f"[warn] Failed to fetch {manifest_url}: {exc}", file=sys.stderr)
                manifest_cache[manifest_url] = None

        upstream_list = manifest_cache[manifest_url]
        if not upstream_list:
            continue

        internal_name = entry.get("internalName")
        upstream_match = next(
            (
                item
                for item in upstream_list
                if (internal_name and item.get("internalName") == internal_name)
                or item.get("url") == plugin_url
            ),
            None,
        )
        if not upstream_match:
            print(
                f"[warn] Plugin '{internal_name or entry.get('name')}' not found in {manifest_url}",
                file=sys.stderr,
            )
            continue

        updated_entry: dict[str, Any] = {}
        for field in SYNC_FIELDS:
            if field in upstream_match:
                updated_entry[field] = upstream_match[field]

        if updated_entry != entry:
            old_ver = entry.get("version")
            new_ver = updated_entry.get("version")
            name = updated_entry.get("internalName") or updated_entry.get("name")
            if old_ver != new_ver:
                updates.append(f"{name}: v{old_ver} -> v{new_ver}")
            else:
                updates.append(f"{name}: metadata updated (v{new_ver})")
            plugins[idx] = updated_entry
            changed = True

    if changed:
        with plugins_path.open("w", encoding="utf-8", newline="\n") as f:
            json.dump(plugins, f, ensure_ascii=False, indent=4)
            f.write("\n")
        print("Updated plugins:")
        for line in updates:
            print(f"  - {line}")
    else:
        print("All external plugins are already up to date.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
