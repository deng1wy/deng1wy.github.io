#!/usr/bin/env python3
"""Generate status.json for fyzm.loc.cc card pages.

Parses hongguo.html / music.html for GitHub repo cards, then queries the
GitHub API once per repo (authenticated in Actions via GITHUB_TOKEN, so the
5000/hour limit applies instead of 60/hour unauthenticated per visitor IP).
Pages then read this single file instead of calling api.github.com per card.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ["hongguo.html", "music.html"]
TOKEN = os.environ.get("GITHUB_TOKEN", "")


def card_repos():
    repos = []
    for page in PAGES:
        html = (ROOT / page).read_text(encoding="utf-8")
        for m in re.finditer(r'class="repo-link"[^>]*href="https://github\.com/([^"/]+)/([^"/#?]+)"', html):
            key = f"{m.group(1)}/{m.group(2).removesuffix('.git')}"
            if key not in repos:
                repos.append(key)
    return repos


def api(path):
    req = urllib.request.Request(
        f"https://api.github.com{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "fyzm-status-updater",
            **({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def repo_status(key):
    status, data = api(f"/repos/{key}/releases/latest")
    if status == 200:
        return {"s": "ok", "v": data.get("tag_name") or data.get("name")}
    if status != 404:
        return None  # transient / rate limited: keep previous entry
    status, _ = api(f"/repos/{key}")
    if status == 404:
        return {"s": "gone", "v": None}
    if status != 200:
        return None
    status, data = api(f"/repos/{key}/releases?per_page=1")
    if status != 200:
        return None
    v = (data[0].get("tag_name") or data[0].get("name")) if data else None
    return {"s": "ok", "v": v}


def main():
    out_path = ROOT / "status.json"
    previous = {}
    if out_path.exists():
        try:
            previous = json.loads(out_path.read_text(encoding="utf-8")).get("repos", {})
        except (ValueError, AttributeError):
            previous = {}
    repos = {}
    failed = []
    for key in card_repos():
        result = repo_status(key)
        if result is None:
            failed.append(key)
            if key in previous:
                repos[key] = previous[key]  # never turn a known card yellow on a transient failure
        else:
            repos[key] = result
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "repos": repos,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"status.json: {len(repos)} repos, {len(failed)} transient failures kept previous")
    if failed:
        print("failed:", ", ".join(failed), file=sys.stderr)


if __name__ == "__main__":
    main()
