#!/usr/bin/env python3
"""Build the ZIP of the ChatGPT plugin in chatgpt/ to upload at platform.openai.com/plugins.

The ChatGPT desktop app and Codex load chatgpt/ as it is, and their plugin
loader reads a remote MCP server as `type`, `url` and `headers` only: an
`extensions` object in chatgpt/mcp.json makes it drop the whole server, so
the plugin installs with no Prized tools and nothing to sign in to (ChatGPT
desktop 26.1215.22330, codex 0.179.0-alpha.5.1, 2026-12-18). OpenAI's
submission portal needs that object: without extensions["com.openai"].auth it
refuses the upload as mcp_auth_incomplete. OpenAI says the upload rules do not
apply to local development, so the folder stays in the form the app loads and
this script writes the portal's form into the ZIP only:

  https://developers.openai.com/plugins/deploy/submission#configure-authentication-for-submission
  https://developers.openai.com/plugins/deploy/submission-errors#incomplete-mcp-authentication

    python3 .github/scripts/build_chatgpt_plugin.py chatgpt prized-chatgpt.zip
    python3 .github/scripts/check_chatgpt_plugin.py chatgpt --zip prized-chatgpt.zip

The ZIP has plugin.json, mcp.json, skills/ and assets/ at its root, and no
README. Standard library only.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import zipfile
from pathlib import Path

# The server's OAuth settings for the portal, and their only copy. Prized signs the person in on its own
# page; ChatGPT identifies itself with a Client ID Metadata Document, so it needs no registered client.
SUBMISSION_AUTH = {
    "type": "oauth",
    "authorizationUrl": "https://prized.dev/oauth/authorize",
    "tokenUrl": "https://api.prized.dev/oauth/token",
    "client": {"mode": "cimd"},
    "baseScopes": ["boxes:write", "sandboxes:write"],
    # Ask only for the scopes the plugin's tools use.
    "defaultScopes": ["boxes:write", "sandboxes:write", "workspace:read", "secrets:read"],
}
# A fixed time for every entry, so the same tree always builds the same bytes.
EPOCH = (2026, 1, 1, 0, 0, 0)


def package_files(root: Path) -> list[Path]:
    """The files that go in the ZIP: everything under root but its README, caches and stray ZIPs."""
    return sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink()
                  and "__pycache__" not in p.parts and p.suffix != ".zip"
                  and p.name != ".DS_Store" and p.relative_to(root).as_posix() != "README.md")


def submission_mcp(source: dict) -> dict:
    """chatgpt/mcp.json as the portal wants it: each server gets extensions["com.openai"].auth."""
    doc = copy.deepcopy(source)
    for server in (doc.get("mcpServers") or {}).values():
        if isinstance(server, dict):
            server.setdefault("extensions", {}).setdefault("com.openai", {})["auth"] = copy.deepcopy(SUBMISSION_AUTH)
    return doc


def mcp_bytes(doc: dict) -> bytes:
    return (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def zip_contents(root: Path) -> dict[str, bytes]:
    """Every entry of the ZIP built from root, by name: the files as they are, and mcp.json with the auth block."""
    contents = {}
    for path in package_files(root):
        name = path.relative_to(root).as_posix()
        data = path.read_bytes()
        if name == "mcp.json":
            data = mcp_bytes(submission_mcp(json.loads(data.decode("utf-8"))))
        contents[name] = data
    return contents


def build_zip(root: Path, out: Path) -> int:
    contents = zip_contents(root)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in contents.items():
            info = zipfile.ZipInfo(name, EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return len(contents)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("root", type=Path, help="the plugin folder, e.g. chatgpt")
    ap.add_argument("out", type=Path, nargs="?", default=Path("prized-chatgpt.zip"),
                    help="where to write the ZIP (default: prized-chatgpt.zip)")
    args = ap.parse_args(argv)
    if not (args.root / "mcp.json").is_file() or not (args.root / "plugin.json").is_file():
        print(f"{args.root}: not the plugin folder (no plugin.json or mcp.json)", file=sys.stderr)
        return 1
    try:
        n = build_zip(args.root, args.out)
    except (ValueError, OSError) as e:
        print(f"{args.root}: cannot build the ZIP ({e})", file=sys.stderr)
        return 1
    print(f"wrote {args.out} ({n} files; mcp.json carries the OAuth settings the portal needs)")
    print(f"check it: python3 .github/scripts/check_chatgpt_plugin.py {args.root} --zip {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
