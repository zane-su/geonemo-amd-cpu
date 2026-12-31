#!/usr/bin/env python3
"""Check the staged source snapshot or a clean source archive. No network access."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = {"docs", "geo", "LICENSES", "scripts", "tests", "validation"}
TOP = {
    "README.md",
    "README.zh-CN.md",
    "LICENSE",
    "NOTICE",
    "SECURITY.md",
    "THIRD_PARTY.md",
    "CONTRIBUTING.md",
    ".gitignore",
    ".gitattributes",
    "ruff.toml",
    "geoctl.py",
    "maritimectl.py",
}
KINDS = {".txt", ".json", ".lock", ".sha256", ".py", ".sh", ".md", ".hosts"}
SECRET = re.compile(
    r"-----BEGIN [\w ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{24,}"
    r"|https?://[^/\s:@]+:[^/\s@]+@|(?:[?&])(?:sig|access_token|X-Amz-Signature)="
    r"|/(?:home|Users)/[^/\s]+/"
)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def snapshot():
    if (ROOT / ".git").exists():

        def git(*args):
            return subprocess.check_output(["git", "-C", ROOT, *args])

        items = git("ls-files", "-s", "-z").decode().split("\0")
        for item in filter(None, items):
            meta, name = item.split("\t", 1)
            mode, sha, stage = meta.split()
            require(mode in ("100644", "100755") and stage == "0", f"Invalid entry {name}")
            yield name, git("cat-file", "blob", sha)
    else:
        for path in ROOT.rglob("*"):
            require(not path.is_symlink(), f"Unexpected symlink {path.name}")
            if path.is_file():
                yield path.relative_to(ROOT).as_posix(), path.read_bytes()


def main():
    entries = dict(snapshot())
    require(TOP <= entries.keys(), "Missing release files. Stage the intended sources first.")
    links = 0
    screenshots = {}
    for name, content in entries.items():
        path = PurePosixPath(name)
        if path.parent == PurePosixPath("docs/screenshots") and path.suffix == ".png":
            require(
                len(content) < 1024 * 1024 and content.startswith(b"\x89PNG\r\n\x1a\n"),
                f"Invalid screenshot {name}",
            )
            screenshots[name] = hashlib.sha256(content).hexdigest()
            continue
        require(
            name in TOP or (path.parts[0] in PUBLIC and path.suffix in KINDS),
            f"Unexpected file {name}",
        )
        require(len(content) < 512 * 1024 and b"\0" not in content, f"Large or binary file {name}")
        text = content.decode("utf-8")
        require(not SECRET.search(text), f"Check for machine-specific or private data in {name}")
        if name.endswith(".json"):
            json.loads(text)
        if not name.endswith(".md"):
            continue
        for ref in re.findall(r"\[[^\]\n]+\]\(([^)\n]+)\)", text):
            url = urlsplit(ref)
            if url.scheme or not url.path:
                continue
            target = (ROOT / path.parent / unquote(url.path)).resolve()
            rel = target.relative_to(ROOT).as_posix()
            require(
                rel in entries or any(p.startswith(rel + "/") for p in entries),
                f"Broken link {name} -> {ref}",
            )
            links += 1

    # Only reviewed captures are allowed in the source archive.
    expected = "".join(f"{screenshots[n]}  {n}\n" for n in sorted(screenshots)).encode()
    require(
        expected and entries.get("docs/screenshots.sha256") == expected,
        "Screenshot set changed. Review the images and docs/screenshots.sha256.",
    )
    summary = json.loads(entries["validation/ryzen-ai-max-395.json"])
    variables = dict(
        line.split("=", 1)
        for line in entries["geo/locks/sources.sh"].decode().splitlines()
        if line and not line.startswith("#")
    )
    require(summary["upstream"] == variables["REV"], "Upstream release changed")
    files = ("kernels.py", "embed.py", "sentinel.py", "table.py")
    hashes = {name: hashlib.sha256(entries["geo/" + name]).hexdigest() for name in files}
    code = json.dumps([variables["REV"], hashes], sort_keys=True).encode()
    require(
        summary["table"]["producer_revision"] == "sha256:" + hashlib.sha256(code).hexdigest(),
        "Validation refers to a different CPU producer",
    )
    offline = summary["offline"]
    online = summary["online"]
    require(
        online["top14"]
        and len(offline["matches"]) == sum(offline["by_date"].values()) == 14
        and offline["rows"] == online["vectors"] == 910,
        "Inconsistent validation record",
    )
    print(
        f"Release OK. {len(entries)} files ({len(screenshots)} screenshots), {sum(map(len, entries.values()))} bytes, {links} relative links. Producer identity matches."
    )


if __name__ == "__main__":
    main()
