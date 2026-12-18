#!/usr/bin/env python3
"""Check the ChatGPT plugin in chatgpt/, and its upload ZIP, against OpenAI's published package rules.

The plugin is one hosted MCP server (chatgpt/mcp.json) plus skills, for
ChatGPT on the web, the phone and the desktop app, and Codex. OpenAI has no
public offline validator: the submission portal validates the ZIP on upload.
This script applies the rules OpenAI documents, so a mistake shows up here
first:

  https://developers.openai.com/plugins/deploy/submission-errors
  https://developers.openai.com/plugins/deploy/submission#automatically-provide-submission-and-review-information
  https://developers.openai.com/plugins/build/plugins#configure-mcp-authentication
  https://developers.openai.com/plugins/build/skills#connect-skills-to-mcp-tools
  https://developers.openai.com/plugins/plugin-guidelines
  https://agent-plugins.org/schemas/1.0.0/plugin.schema.json

The folder and the ZIP differ in one place. The ChatGPT desktop app and
Codex load the folder, and read a remote server in mcp.json as type, url and
headers only: an extensions object makes them drop the server. So the folder
must not carry one, and the ZIP, which build_chatgpt_plugin.py makes for the
portal, must carry a complete extensions["com.openai"].auth.

It also enforces rules of our own: the package names Codex, never Claude
(this edition is for OpenAI's directory); nothing in it quotes a price, and
the listing says nothing of plans, trials or credit; every tool a skill or a
review case names is one the hosted server publishes (TOOLS); and the package
keeps out what the Claude plugin keeps out (.github/scripts/test_plugin.py):
scripts and other non-text files, a download piped into a shell, and an API
key read from the environment.

  python3 .github/scripts/check_chatgpt_plugin.py chatgpt
  python3 .github/scripts/build_chatgpt_plugin.py chatgpt prized-chatgpt.zip
  python3 .github/scripts/check_chatgpt_plugin.py chatgpt --zip prized-chatgpt.zip

Standard library only. Exit 0 when the package passes, 1 with a list of
problems otherwise. What only blocks the final submission (the demo video
URL) is printed under "not ready to submit" and does not fail the check.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import tempfile
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

import build_chatgpt_plugin as build

SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
MCP_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
# The hosted server's tools: a published contract (docs/plans/hosted-mcp.md in prized-dev/doppel).
TOOLS = frozenset({
    "get_profile", "list_boxes", "create_box", "resume_box", "pause_box", "run_on_box", "get_box_process",
    "stop_box_process", "read_box_file", "write_box_file", "list_sandboxes", "create_sandbox", "run_in_sandbox",
    "read_sandbox_file", "write_sandbox_file", "fork_sandbox", "pause_sandbox", "resume_sandbox", "delete_sandbox",
    # Managing a box (doppel #3030).
    "get_box", "rename_box", "set_box_auto_pause", "resize_box", "grow_box_disk", "move_box", "fork_box",
    "rebuild_box", "delete_box", "get_operation", "get_box_metrics",
    # The rest of sandboxes (doppel #3032).
    "get_sandbox", "list_sandbox_templates", "extend_sandbox", "set_sandbox_timeout", "keep_sandbox_running",
    "get_sandbox_port", "open_sandbox_port", "close_sandbox_port",
    # Around a box (doppel #3033).
    "list_snapshots", "create_snapshot", "restore_snapshot", "delete_snapshot", "list_shared_ports",
    "share_box_port", "unshare_box_port", "list_environments", "upgrade_box_environment",
    # Reading the workspace and its secrets' names (doppel #3041).
    "get_workspace", "list_members", "list_workspace_activity", "get_workspace_policies", "list_secrets",
    # Attaching an existing secret to the person's own box (doppel #3048; an opt-in permission).
    "attach_secret_to_box", "detach_secret_from_box",
    # The CLI's sign-in, approved from the connection (doppel #3034, #3049; behind a flag).
    "approve_cli_sign_in",
})
# A backticked name in a skill that reads as one of those tools.
TOOL_LIKE = re.compile(r"`([a-z]+(?:_[a-z]+)*_(?:box|boxes|sandbox|sandboxes|file|process|profile))`")
# OAuth fields of a remote server's extensions["com.openai"].auth (Package your plugin, OAuth configuration reference).
AUTH_KEYS = {"type", "authorizationUrl", "tokenUrl", "registrationUrl", "client", "authorizationServerBase", "resource",
             "baseScopes", "defaultScopes", "oidcEnabled", "oidcConfigurationUrl", "oidcUserinfoEndpoint",
             "oidcScopesSupported"}
AUTH_URLS = ("authorizationUrl", "tokenUrl", "registrationUrl", "authorizationServerBase", "resource",
             "oidcConfigurationUrl", "oidcUserinfoEndpoint")
SECRET_KEY = re.compile(r"secret|password|passwd|api_?key|private_?key|access_?token|refresh_?token|bearer|credential",
                        re.I)
CASE_KEYS = {"description", "prompt", "tools_triggered", "expected_behavior", "file_attachment_urls",
             "expected_output_url"}
REVIEW_KEYS = {"test_cases", "demo_recording_url", "commerce", "commerce_description"}
ROOT_KEYS = {"$schema", "name", "version", "description", "author", "homepage",
             "repository", "license", "keywords", "extensions"}
AUTHOR_KEYS = {"name", "email", "url"}
CATEGORIES = {"Productivity", "Creativity", "Developer Tools", "Business & Operations",
              "Data & Analytics", "Communication", "Education & Research", "Security",
              "Finance", "Healthcare", "Travel", "Entertainment", "Other"}
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
                    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$")
NAME_SCHEMA = re.compile(r"^(?!.*(?:--|\.\.))[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")
NAME_SUBMIT = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")  # OpenAI: lowercase letters, numbers and single hyphens
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
# Unicode categories outside OpenAI's "supported text": control characters (tab and newline
# aside), invisible formatting characters, and the line and paragraph separators.
UNSUPPORTED_CATEGORIES = ("Cc", "Cf", "Zl", "Zp")
PRICE = re.compile(r"\$\s?\d")
PROMO = re.compile(r"free (credit|trial|tier)|\btrial\b|no card|discount|promo|coupon", re.I)
# The listing (guidelines 1.3, 5.1): no pricing, plans, trials, credit or promotions, and no comparisons.
LISTING_COMMERCE = re.compile(r"\b(pric(e|es|ed|ing)|plans?|subscri\w*|trials?|credits?|free|discounts?|promo\w*|coupons?"
                              r"|upgrade\w*|checkout|cheap\w*|billing|offer)\b|[$€£]|%\s*off\b", re.I)
COMPARISON = re.compile(r"\b(better|faster|cheaper|easier|safer) than\b|\bvs\b\.?|\bversus\b|\bcompared (to|with)\b"
                        r"|\balternative to\b|\bunlike\b", re.I)
FORBIDDEN_FILES = (".app.json", ".mcp.json", "hooks", ".claude-plugin", ".codex-plugin")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".svg")
# Text and images only: no scripts or programs in the package.
ACCEPTED = (".md", ".txt", ".json", ".yaml", ".yml", ".png", ".jpg", ".jpeg", ".gif", ".webp")
# A download piped into a shell. The one a skill may run, on the user's approval, is Prized's own
# installer, written exactly as OWN_INSTALLERS has it; any other is refused.
PIPE_TO_SHELL = re.compile(r"\b(curl|wget|irm|iwr|Invoke-RestMethod|Invoke-WebRequest)\b[^\n`]*\|\s*(?:sudo\s+)?(?:\w+=\S+\s+)*(sh|bash|zsh|iex|Invoke-Expression)\b", re.I)
OWN_INSTALLERS = ("curl -fsSL https://prized.dev/install.sh | sh", "irm https://prized.dev/install.ps1 | iex")


def foreign_pipe_to_shell(text: str) -> bool:
    """True if text pipes a download into a shell other than Prized's own installer line."""
    for line in OWN_INSTALLERS:
        text = text.replace(line, "")
    return bool(PIPE_TO_SHELL.search(text))
# Reading a key from the user's environment: the CLI keeps the key; the skill never reads it.
ENV_KEY = re.compile(r"PRIZED_API_KEY|\$\{?[A-Z0-9_]*(API_KEY|TOKEN|SECRET)\b")


def text_ok(value: str, one_line: bool) -> bool:
    if any(ch not in "\t\n" and unicodedata.category(ch) in UNSUPPORTED_CATEGORIES for ch in value):
        return False
    if one_line and ("\n" in value or "\r" in value):
        return False
    return bool(value.strip())


def https_ok(url: object, limit: int = 1024) -> bool:
    return (isinstance(url, str) and url.startswith("https://") and len(url) <= limit
            and "@" not in url.split("/")[2] and " " not in url and len(url) > len("https://"))


def luminance(hex_color: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def png_size(data: bytes) -> tuple[int, int] | None:
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def check_image(root: Path, field: str, rel: object, problems: list[str]) -> None:
    if not isinstance(rel, str) or not rel.startswith("./"):
        problems.append(f"{field}: must be a ./-prefixed path inside the plugin")
        return
    path = (root / rel).resolve()
    if root.resolve() not in path.parents or not path.is_file():
        problems.append(f"{field}: {rel} is not a file inside the plugin")
        return
    if not rel.lower().endswith(IMAGE_EXT):
        problems.append(f"{field}: {rel} must be PNG, JPEG, WebP or SVG")
        return
    data = path.read_bytes()
    if len(data) > 5 * 1024 * 1024:
        problems.append(f"{field}: {rel} is over 5 MiB")
    if not rel.lower().endswith(".png"):
        problems.append(f"{field}: {rel}: this check verifies PNG icons only; use a square PNG")
        return
    size = png_size(data)
    if size is None:
        problems.append(f"{field}: {rel} is not a PNG")
        return
    w, h = size
    if w != h:
        problems.append(f"{field}: {rel} is {w}x{h}, must be square")
    if w < 48 or w > 4096:
        problems.append(f"{field}: {rel} is {w}px, must be 48 to 4096")


def front_matter(text: str) -> tuple[dict[str, str], str] | None:
    """The simple `key: value` front matter our skills use. Nested keys are skipped."""
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 3)
    if end < 0:
        return None
    fields: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if not line.strip() or line.startswith((" ", "\t", "#")):
            continue
        key, sep, value = line.partition(":")
        if not sep:
            return None
        value = value.strip()
        if value[:1] in (">", "|", "[", "{", "&", "*", "!", "%", "@", "`") or ": " in value or " #" in value:
            return None  # valid YAML maybe, or not, but not the plain one-line form this check can read
        fields[key.strip()] = value.strip('"').strip("'")
    return fields, text[end + 4:].lstrip("-\n")


def unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def read_agent_yaml(lines: list[str]) -> dict[str, dict[str, object]] | str:
    """The plain YAML our agents/openai.yaml files use, or why this check cannot read it:

        interface:
          display_name: "..."
        dependencies:
          tools:
            - type: "mcp"
              value: "prized"

    Top-level keys are mappings; their keys hold a scalar, or a list of scalars or of one-level mappings.
    """
    sections: dict[str, dict[str, object]] = {}
    current: dict[str, object] | None = None
    items: list[object] | None = None  # the list being read, under a second-level key with no value
    item: dict[str, str] | None = None  # the mapping being read, in that list
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if "\t" in line:
            return "this check reads plain `key: value` lines with two-space indentation only"
        indent = len(line) - len(line.lstrip(" "))
        text = line.strip()
        if indent == 4 and text.startswith("- ") and items is not None:
            entry = text[2:].strip()
            key, sep, value = entry.partition(":")
            if sep and key.strip() and " " not in key.strip():
                item = {key.strip(): unquote(value.strip())}
                items.append(item)
            else:
                item = None
                items.append(unquote(entry))
            continue
        if indent == 6 and item is not None:
            key, sep, value = text.partition(":")
            if not sep or not key.strip() or not value.strip():
                return "this check reads plain `key: value` lines with two-space indentation only"
            item[key.strip()] = unquote(value.strip())
            continue
        key, sep, value = text.partition(":")
        key, value = key.strip(), value.strip()
        if not sep or not key:
            return "this check reads plain `key: value` lines with two-space indentation only"
        if indent == 0:
            if value:
                return f"{key} must be a mapping"
            current, items, item = sections.setdefault(key, {}), None, None
        elif indent == 2 and current is not None:
            item = None
            if value:
                current[key], items = unquote(value), None
            else:
                items = []
                current[key] = items
        else:
            return "this check reads plain `key: value` lines with two-space indentation only"
    return sections


def check_skill_agent(entry: Path, server: tuple[str, str] | None, problems: list[str]) -> None:
    """skills/<skill>/agents/openai.yaml: the skill's name in the app, and its dependency on the plugin's
    MCP server, declared as OpenAI's skills guide shows (Build skills, Connect skills to MCP tools)."""
    path = entry / "agents" / "openai.yaml"
    where = f"skills/{entry.name}/agents/openai.yaml"
    if not path.exists() and not path.is_symlink():
        problems.append(f"{where}: required; it declares the skill's dependency on the plugin's MCP server")
        return
    if path.is_symlink() or not path.is_file():
        problems.append(f"{where}: must be a regular file")
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        problems.append(f"{where}: not UTF-8")
        return
    sections = read_agent_yaml(lines)
    if isinstance(sections, str):
        problems.append(f"{where}: {sections}")
        return
    for key in sorted(set(sections) - {"interface", "policy", "dependencies"}):
        problems.append(f"{where}: {key} is not a supported key")
    ui = sections.get("interface")
    if ui is None:
        problems.append(f"{where}: interface is required when the file is included")
    else:
        for key in ("display_name", "short_description"):
            value = ui.get(key, "")
            if not isinstance(value, str) or not value.strip() or not text_ok(value, True):
                problems.append(f"{where}: interface.{key} is required, one line of supported text")
        if "default_prompt" in ui and (not isinstance(ui["default_prompt"], str) or not ui["default_prompt"].strip()
                                       or not text_ok(ui["default_prompt"], True)):
            problems.append(f"{where}: interface.default_prompt must be non-empty when provided")
        shown = " ".join(str(v) for v in ui.values())
        if re.search(r"\bClaude\b", shown):
            problems.append(f"{where}: mentions Claude; this edition names Codex")
        if PRICE.search(shown) or PROMO.search(shown):
            problems.append(f"{where}: quotes a price or an offer")
    deps = sections.get("dependencies", {})
    for key in sorted(set(deps) - {"tools"}):
        problems.append(f"{where}: dependencies.{key}: only dependencies.tools is supported")
    tools = deps.get("tools", [])
    if not isinstance(tools, list) or not all(isinstance(t, dict) for t in tools):
        problems.append(f"{where}: dependencies.tools must be a list of mappings")
        return
    if server is None:
        return
    name, url = server
    mcp = [t for t in tools if t.get("type") == "mcp"]
    for t in tools:
        if t.get("type") != "mcp":
            problems.append(f"{where}: dependencies.tools: type must be mcp")
        elif t.get("value") != name:
            problems.append(f"{where}: dependencies.tools: value {t.get('value')!r} is not the plugin's server ({name!r} in mcp.json)")
        if t.get("transport") != "streamable_http":
            problems.append(f"{where}: dependencies.tools: transport must be streamable_http, as mcp.json's server is")
        if "url" in t and t["url"] != url:
            # The server's URL lives in mcp.json alone; a copy here would drift when the hostname changes.
            problems.append(f"{where}: dependencies.tools: url {t['url']!r} differs from mcp.json's {url!r}; leave it out")
        if not str(t.get("description", "")).strip() or not text_ok(str(t.get("description", "")), True):
            problems.append(f"{where}: dependencies.tools: description is required, one line")
        for key in sorted(set(t) - {"type", "value", "description", "transport", "url"}):
            problems.append(f"{where}: dependencies.tools: {key} is not a supported key")
    if not mcp:
        problems.append(f"{where}: declare the dependency on the plugin's MCP server under dependencies.tools "
                        f"(type mcp, value {name!r})")


def check_skills(root: Path, plugin_name: str, server: tuple[str, str] | None, problems: list[str]) -> list[str]:
    skills_dir = root / "skills"
    if not skills_dir.is_dir():
        problems.append("skills/: missing; the plugin needs at least one skill")
        return []
    names: list[str] = []
    for entry in sorted(skills_dir.iterdir()):
        if entry.name.startswith("."):
            problems.append(f"skills/{entry.name}: skill directories must not start with '.'")
            continue
        if entry.is_symlink() or not entry.is_dir():
            problems.append(f"skills/{entry.name}: not imported; each skill must be a real directory")
            continue
        manifest = entry / "SKILL.md"
        if not manifest.is_file():
            problems.append(f"skills/{entry.name}: missing SKILL.md")
            continue
        try:
            text = manifest.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            problems.append(f"skills/{entry.name}/SKILL.md: not UTF-8")
            continue
        parsed = front_matter(text)
        if parsed is None:
            problems.append(f"skills/{entry.name}/SKILL.md: needs YAML front matter between --- lines")
            continue
        fields, body = parsed
        name, desc = fields.get("name", ""), fields.get("description", "")
        if not name:
            problems.append(f"skills/{entry.name}/SKILL.md: name is required")
        elif not text_ok(name, True) or not NAME_SUBMIT.match(name) or name != entry.name:
            problems.append(f"skills/{entry.name}/SKILL.md: name must be the directory name, in lowercase letters, digits and single hyphens")
        if not desc:
            problems.append(f"skills/{entry.name}/SKILL.md: description is required")
        elif not text_ok(desc, True):
            problems.append(f"skills/{entry.name}/SKILL.md: description has unsupported characters")
        elif len(desc) > 1024:
            problems.append(f"skills/{entry.name}/SKILL.md: description is {len(desc)} characters, max 1024")
        if not body.strip():
            problems.append(f"skills/{entry.name}/SKILL.md: instructions must not be empty")
        if len(f"{plugin_name}:{name}") > 64:
            problems.append(f"skills/{entry.name}: '{plugin_name}:{name}' is over 64 characters")
        if name in names:
            problems.append(f"skills/{entry.name}: duplicate skill name {name}")
        if "metadata" in fields:
            problems.append(f"skills/{entry.name}/SKILL.md: OpenAI ignores `metadata`; drop it")
        if re.search(r"\bClaude\b", text):
            problems.append(f"skills/{entry.name}/SKILL.md: mentions Claude; this edition names Codex")
        if PRICE.search(text) or PROMO.search(text):
            problems.append(f"skills/{entry.name}/SKILL.md: quotes a price or an offer; link https://prized.dev/pricing instead")
        if foreign_pipe_to_shell(text):
            problems.append(f"skills/{entry.name}/SKILL.md: pipes a download into a shell; only Prized's own installer line is allowed "
                            f"({' or '.join(OWN_INSTALLERS)})")
        for tool in sorted(set(TOOL_LIKE.findall(text)) - TOOLS):
            problems.append(f"skills/{entry.name}/SKILL.md: `{tool}` is not a tool the Prized server publishes")
        check_skill_agent(entry, server, problems)
        names.append(name)
    for stray in skills_dir.iterdir():
        if stray.is_file():
            problems.append(f"skills/{stray.name}: files directly under skills/ are not imported")
    if not names:
        problems.append("skills/: no valid skill")
    return names


def url_ok(url: object, limit: int = 2048) -> bool:
    """An absolute HTTPS URL with a host, no credentials and no fragment."""
    return https_ok(url, limit) and "#" not in str(url) and bool(str(url).split("/")[2])


def secret_keys(value: object, where: str) -> list[str]:
    """Every key under value that names a secret: none belongs in the package."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, inner in value.items():
            if SECRET_KEY.search(str(key)):
                found.append(f"{where}.{key}")
            found += secret_keys(inner, f"{where}.{key}")
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            found += secret_keys(inner, f"{where}[{i}]")
    return found


def check_auth(auth: object, where: str, problems: list[str]) -> None:
    """A remote server's OAuth settings, complete for the chosen client mode (Configure authentication for
    submission): authorizationUrl and tokenUrl always, registrationUrl for dcr, clientId for provided, and
    only mode in client for dcr and cimd."""
    if not isinstance(auth, dict):
        problems.append(f"{where}: required; the Prized server needs sign-in, so auth.type is oauth")
        return
    if auth.get("type") not in ("oauth", "mixed"):
        problems.append(f"{where}.type: must be oauth (or mixed); public remote MCP submissions take no API keys "
                        f"or fixed bearer tokens, and the Prized server needs sign-in")
        return
    for key in sorted(set(auth) - AUTH_KEYS):
        problems.append(f"{where}.{key}: not an OAuth setting OpenAI documents")
    for key in AUTH_URLS:
        if key in auth and not url_ok(auth[key]):
            problems.append(f"{where}.{key}: must be an absolute HTTPS URL with no credentials or fragment")
    for key in ("authorizationUrl", "tokenUrl"):
        if key not in auth:
            problems.append(f"{where}.{key}: required for oauth, even when the server publishes OAuth metadata")
    client = auth.get("client")
    mode = client.get("mode") if isinstance(client, dict) else None
    if mode not in ("provided", "dcr", "cimd"):
        problems.append(f"{where}.client.mode: one of provided, dcr, cimd")
    elif mode in ("dcr", "cimd") and set(client) != {"mode"}:
        problems.append(f"{where}.client: for {mode}, include only mode")
    elif mode == "provided":
        if not isinstance(client.get("clientId"), str) or not client["clientId"].strip():
            problems.append(f"{where}.client.clientId: required for provided")
        for key in sorted(set(client) - {"mode", "clientId", "tokenEndpointAuthMethod"}):
            problems.append(f"{where}.client.{key}: not allowed; enter a client secret in the portal, never in the ZIP")
    if mode == "dcr" and "registrationUrl" not in auth:
        problems.append(f"{where}.registrationUrl: required for dcr")
    for key in ("baseScopes", "defaultScopes", "oidcScopesSupported"):
        if key in auth and (not isinstance(auth[key], list)
                            or not all(isinstance(s, str) and s.strip() and " " not in s for s in auth[key])):
            problems.append(f"{where}.{key}: a list of scopes, each one word")


# What the desktop app's plugin loader reads in a remote server (codex-rs/codex-mcp/src/agent_plugin_config.rs, a
# serde struct with deny_unknown_fields): any other field and it drops the server.
APP_SERVER_KEYS = {"type", "url", "headers"}


def check_mcp(root: Path, problems: list[str], submission: bool = False) -> tuple[str, str] | None:
    """mcp.json: exactly one remote server, HTTPS, no headers, no secrets. In the folder (submission False) it
    carries nothing else, so the desktop app loads it; in the upload ZIP (True) it also carries OAuth settings
    complete for its client mode. Returns the server's (name, url), or None when there is no usable one."""
    path = root / "mcp.json"
    if not path.is_file() or path.is_symlink():
        problems.append("mcp.json: required at the plugin root; it declares the hosted Prized server")
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        problems.append(f"mcp.json: not valid JSON ({e})")
        return None
    if not isinstance(doc, dict):
        problems.append("mcp.json: must be a JSON object")
        return None
    if doc.get("$schema") != MCP_SCHEMA:
        problems.append(f"mcp.json: $schema must be {MCP_SCHEMA}")
    for key in sorted(set(doc) - {"$schema", "mcpServers"}):
        problems.append(f"mcp.json: {key} is not allowed at the root")
    for key in secret_keys(doc, "mcp.json"):
        problems.append(f"{key}: no secrets in the package; enter them in the portal")
    servers = doc.get("mcpServers")
    if not isinstance(servers, dict) or len(servers) != 1:
        problems.append("mcp.json: mcpServers must declare exactly one server (only one can be connected per plugin, "
                        "and plugin-level review cases need exactly one)")
        return None
    (name, server), = servers.items()
    where = f"mcp.json: mcpServers.{name}"
    if not isinstance(name, str) or not NAME_SUBMIT.match(name):
        problems.append(f"{where}: the server name must be lowercase letters, digits and single hyphens")
    if not isinstance(server, dict):
        problems.append(f"{where}: must be an object")
        return None
    if server.get("type") != "streamable-http":
        problems.append(f"{where}.type: must be streamable-http, a remote server (a local one makes the plugin Desktop only)")
    url = server.get("url")
    if not url_ok(url, 1024):
        problems.append(f"{where}.url: must be an absolute HTTPS URL with no credentials or fragment")
    if "headers" in server:
        problems.append(f"{where}.headers: not allowed; public remote MCP submissions take no server headers")
    if not submission:
        if "extensions" in server:
            problems.append(f"{where}.extensions: leave it out of the folder. The ChatGPT desktop app and Codex read a "
                            "plugin's remote server as type, url and headers only, and drop the whole server over any "
                            "other field: the plugin installs with no Prized tools and nothing to sign in to. "
                            "build_chatgpt_plugin.py adds the OAuth settings the portal needs to the upload ZIP")
        for key in sorted(set(server) - APP_SERVER_KEYS - {"extensions"}):
            problems.append(f"{where}.{key}: not allowed; the desktop app reads a remote server as type, url and "
                            "headers only, and drops the server over any other field")
        return (name, url) if isinstance(url, str) else None
    for key in sorted(set(server) - APP_SERVER_KEYS - {"extensions"}):
        problems.append(f"{where}.{key}: not allowed for a remote server")
    ext = (server.get("extensions") or {}).get("com.openai") if isinstance(server.get("extensions"), dict) else None
    if not isinstance(ext, dict):
        problems.append(f"{where}.extensions.com.openai: required, with auth")
        ext = {}
    for key in sorted(set(ext) - {"auth"}):
        problems.append(f"{where}.extensions.com.openai.{key}: not used by this plugin"
                        + ("; review cases go in plugin.json" if key in ("test_cases", "review") else ""))
    check_auth(ext.get("auth"), f"{where}.extensions.com.openai.auth", problems)
    return (name, url) if isinstance(url, str) else None


def check_review(review: object, problems: list[str]) -> None:
    """extensions.com.openai.review: exactly five positive and three negative cases for the initial MCP review,
    each with the fields OpenAI's reference requires, naming only tools the server publishes."""
    where = "extensions.com.openai.review"
    if not isinstance(review, dict):
        problems.append(f"{where}: required; the MCP review needs its test cases")
        return
    for key in ("test_credentials", "reviewer_instructions"):
        if key in review:
            problems.append(f"review.{key}: never in the package; enter it in the portal")
    for key in sorted(set(review) - REVIEW_KEYS - {"test_credentials", "reviewer_instructions"}):
        problems.append(f"{where}.{key}: not a review field OpenAI documents")
    if "commerce" in review and not isinstance(review["commerce"], bool):
        problems.append(f"{where}.commerce: true or false")
    if "commerce_description" in review and (not isinstance(review["commerce_description"], str)
                                             or not text_ok(review["commerce_description"], True)):
        problems.append(f"{where}.commerce_description: one line of text")
    if "demo_recording_url" in review and not isinstance(review["demo_recording_url"], str):
        problems.append(f"{where}.demo_recording_url: a string")
    cases = review.get("test_cases")
    if not isinstance(cases, dict):
        problems.append(f"{where}.test_cases: required, with positive and negative lists")
        return
    for key in sorted(set(cases) - {"positive", "negative"}):
        problems.append(f"{where}.test_cases.{key}: only positive and negative")
    for kind, count, required in (("positive", 5, ("description", "prompt", "tools_triggered", "expected_behavior")),
                                  ("negative", 3, ("description", "prompt"))):
        listed = cases.get(kind)
        if not isinstance(listed, list) or len(listed) != count:
            problems.append(f"{where}.test_cases.{kind}: exactly {count} cases for the initial MCP review")
            continue
        for i, case in enumerate(listed):
            at = f"{where}.test_cases.{kind}[{i}]"
            if not isinstance(case, dict):
                problems.append(f"{at}: must be an object")
                continue
            for key in required:
                if not isinstance(case.get(key), str) or not text_ok(case[key], False):
                    problems.append(f"{at}.{key}: required, non-empty text")
            for key in sorted(set(case) - CASE_KEYS):
                problems.append(f"{at}.{key}: not a test-case field OpenAI documents")
            if len(str(case.get("description", ""))) > 4000:
                problems.append(f"{at}.description: at most 4,000 characters")
            if "tools_triggered" in case:
                named = [t.strip() for t in str(case["tools_triggered"]).split(",")]
                for tool in named:
                    if tool not in TOOLS:
                        problems.append(f"{at}.tools_triggered: {tool!r} is not a tool the Prized server publishes")
            urls = case.get("file_attachment_urls", [])
            if not isinstance(urls, list) or not all(url_ok(u) for u in urls):
                problems.append(f"{at}.file_attachment_urls: a list of HTTPS URLs")
            if "expected_output_url" in case and not url_ok(case["expected_output_url"]):
                problems.append(f"{at}.expected_output_url: an HTTPS URL")


def not_ready(root: Path) -> list[str]:
    """What passes the package check but still blocks the final submission. Printed, never a failure."""
    try:
        m = json.loads((root / "plugin.json").read_text(encoding="utf-8"))
        review = m["extensions"]["com.openai"].get("review") or {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
    gaps = []
    demo = review.get("demo_recording_url") if isinstance(review, dict) else None
    if not isinstance(demo, str) or "TODO" in demo.upper() or not url_ok(demo):
        gaps.append("review.demo_recording_url: a reviewer-accessible video URL replaces the placeholder "
                    f"({demo!r}) before the plugin is submitted for review")
    return gaps


def check(root: Path, submission: bool = False) -> list[str]:
    """Every problem with the plugin at root: the folder the desktop app loads, or (submission) the unpacked ZIP."""
    problems: list[str] = []
    manifest_path = root / "plugin.json"
    if not manifest_path.is_file():
        return [f"{manifest_path}: missing"]
    try:
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        return [f"plugin.json: not valid JSON ({e})"]
    if not isinstance(m, dict):
        return ["plugin.json: must be a JSON object"]

    for path in sorted(p for p in root.rglob("*") if p.is_file() and p.name != ".DS_Store"):
        rel = path.relative_to(root).as_posix()
        if not rel.lower().endswith(ACCEPTED) or path.read_bytes().startswith(b"#!"):
            problems.append(f"{rel}: only text and images in the package, no scripts")
        elif rel.endswith((".md", ".json")) and ENV_KEY.search(path.read_text(encoding="utf-8", errors="replace")):
            problems.append(f"{rel}: reads a key from the environment; the CLI keeps the key")

    for name in FORBIDDEN_FILES:
        if (root / name).exists():
            problems.append(f"{name}: not allowed in a directory submission; the hosted server goes in mcp.json")
    server = check_mcp(root, problems, submission)

    # Agent Plugins 1.0.0 schema.
    if m.get("$schema") != SCHEMA:
        problems.append(f"$schema: must be {SCHEMA}")
    for key in sorted(set(m) - ROOT_KEYS):
        problems.append(f"{key}: not allowed at the root by the Agent Plugins schema")
    name = m.get("name")
    if not isinstance(name, str) or not (1 <= len(name) <= 64) or not NAME_SCHEMA.match(name) or not NAME_SUBMIT.match(name):
        problems.append("name: lowercase letters, digits and single hyphens, at most 64 characters")
        name = str(name)
    if not isinstance(m.get("version"), str) or not SEMVER.match(m["version"]) or len(m["version"]) > 64:
        problems.append("version: must be a semantic version such as 1.0.0")
    desc = m.get("description")
    if not isinstance(desc, str) or not text_ok(desc, False) or len(desc) > 1024:
        problems.append("description: required, supported text, at most 1,024 characters")
    author = m.get("author")
    if not isinstance(author, dict) or not isinstance(author.get("name"), str) or not author["name"].strip():
        problems.append("author.name: required")
    else:
        for key in sorted(set(author) - AUTHOR_KEYS):
            problems.append(f"author.{key}: not allowed by the Agent Plugins schema")
        if len(author["name"]) > 120:
            problems.append("author.name: at most 120 characters")
        if "url" in author and not https_ok(author["url"], 2048):
            problems.append("author.url: must be an HTTPS URL")
    if "homepage" in m and not https_ok(m["homepage"], 2048):
        problems.append("homepage: must be an HTTPS URL")
    if "keywords" in m and (not isinstance(m["keywords"], list) or not all(isinstance(k, str) for k in m["keywords"])):
        problems.append("keywords: must be a list of strings")

    extensions = m.get("extensions") or {}
    if not isinstance(extensions, dict):
        problems.append("extensions: must be an object")
        extensions = {}
    ext = extensions.get("com.openai")
    if not isinstance(ext, dict):
        problems.append("extensions.com.openai: required for the ChatGPT listing")
        ext = {}
    for key in ("apps", "hooks", "mcpServers", "skills"):
        if key in ext:
            problems.append(f"extensions.com.openai.{key}: not allowed in a directory submission; "
                            "declare the server in mcp.json")
    onboarding = ext.get("onboardingSkill")
    if onboarding is not None:
        # Codex reads it as a path to a SKILL.md below the plugin root (core-plugins/src/manifest.rs).
        if (not isinstance(onboarding, str) or ".." in onboarding.split("/") or not onboarding.endswith("/SKILL.md")
                or not (root / onboarding.removeprefix("./")).is_file()):
            problems.append("extensions.com.openai.onboardingSkill: must be the path of a skill's SKILL.md in this plugin, "
                            "such as ./skills/<name>/SKILL.md")
    if "requires_local_executor" in ext:
        problems.append("extensions.com.openai.requires_local_executor: remove it; it marks the whole plugin Desktop only, "
                        "and the plugin works on the web and the phone too")
    check_review(ext.get("review"), problems)

    ui = ext.get("interface")
    if not isinstance(ui, dict):
        problems.append("extensions.com.openai.interface: required")
        ui = {}
    for field, limit, one_line in (("displayName", 30, True), ("shortDescription", 30, True),
                                   ("longDescription", 4000, False), ("developerName", 80, True)):
        value = ui.get(field)
        if not isinstance(value, str) or not text_ok(value, one_line):
            problems.append(f"interface.{field}: required" + (", one line" if one_line else ""))
        elif len(value) > limit:
            problems.append(f"interface.{field}: {len(value)} characters, at most {limit} for the directory")
    if ui.get("category") not in CATEGORIES:
        problems.append(f"interface.category: one of {', '.join(sorted(CATEGORIES))}")
    caps = ui.get("capabilities", [])
    if not isinstance(caps, list) or len(caps) > 20 or not all(
            isinstance(c, str) and text_ok(c, True) and len(c) <= 120 for c in caps):
        problems.append("interface.capabilities: at most 20 one-line labels of at most 120 characters")
    for field in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
        if not https_ok(ui.get(field)):
            problems.append(f"interface.{field}: required for a remote MCP submission, an HTTPS URL of at most 1,024 characters")
    prompts = ui.get("defaultPrompt", [])
    prompts = [prompts] if isinstance(prompts, str) else prompts
    if not isinstance(prompts, list) or len(prompts) > 3:
        problems.append("interface.defaultPrompt: at most three prompts")
    else:
        seen = set()
        for p in prompts:
            if not isinstance(p, str) or not text_ok(p, True) or len(p) > 128:
                problems.append(f"interface.defaultPrompt: {p!r} must be one line of at most 128 characters")
            elif "@" in p:
                problems.append(f"interface.defaultPrompt: {p!r} must not @mention")
            key = " ".join(str(p).split()).casefold()
            if key in seen:
                problems.append(f"interface.defaultPrompt: {p!r} is a duplicate")
            seen.add(key)
    if "brandColor" in ui:
        if not isinstance(ui["brandColor"], str) or not HEX.match(ui["brandColor"]):
            problems.append("interface.brandColor: a six-digit hex color")
        elif contrast(ui["brandColor"], "#FFFFFF") < 2:
            problems.append("interface.brandColor: needs 2:1 contrast against white")
    if "brandColorDark" in ui:
        if not isinstance(ui["brandColorDark"], str) or not HEX.match(ui["brandColorDark"]):
            problems.append("interface.brandColorDark: a six-digit hex color")
        elif contrast(ui["brandColorDark"], "#212121") < 2:
            problems.append("interface.brandColorDark: needs 2:1 contrast against #212121")
    for field in ("logo", "composerIcon"):
        if field not in ui:
            problems.append(f"interface.{field}: required")
        else:
            check_image(root, f"interface.{field}", ui[field], problems)
    pub = ext.get("publication") or {}
    if not isinstance(pub, dict):
        problems.append("extensions.com.openai.publication: must be an object")
        pub = {}
    listing = " ".join([str(m.get("description", "")), str(pub.get("release_notes", ""))]
                       + [str(ui.get(f, "")) for f in ("displayName", "shortDescription", "longDescription")]
                       + [str(x) for x in (caps if isinstance(caps, list) else [])]
                       + [str(x) for x in (prompts if isinstance(prompts, list) else [])])
    if PRICE.search(listing) or PROMO.search(listing):
        problems.append("interface: OpenAI does not allow prices, free trials or promotions in the listing")
    for word in sorted({w.group(0).lower() for w in LISTING_COMMERCE.finditer(listing)}):
        problems.append(f"interface: the listing says {word!r}; it may not mention pricing, plans, trials, credit "
                        "or promotions (plugin guidelines 1.3 and 5.1)")
    for words in sorted({w.group(0).lower() for w in COMPARISON.finditer(listing)}):
        problems.append(f"interface: the listing says {words!r}; it may not compare Prized with other products")
    if re.search(r"\bClaude\b", listing):
        problems.append("interface: the listing mentions Claude; this edition names Codex")
    if re.search(r"\b(MCP|plugin)\b", str(ui.get("displayName", "")), re.I):
        problems.append("interface.displayName: do not append MCP or Plugin to the name")

    if "release_notes" in pub and (not isinstance(pub["release_notes"], str) or not pub["release_notes"].strip()):
        problems.append("publication.release_notes: must be non-empty text")

    check_skills(root, name, server, problems)
    return problems


def check_zip(zip_path: Path, root: Path) -> list[str]:
    """The upload ZIP: built from the folder as it is now, plugin.json at its root, no README, and passing
    the package rules with the OAuth settings in its mcp.json."""
    name = zip_path.name
    if not zip_path.is_file():
        return [f"{zip_path}: no ZIP there; build it with python3 .github/scripts/build_chatgpt_plugin.py "
                f"{root} {zip_path}"]
    try:
        with zipfile.ZipFile(zip_path) as z:
            entries = {i.filename: i for i in z.infolist() if not i.is_dir()}
            for entry in entries:
                parts = PurePosixPath(entry).parts
                if entry.startswith("/") or "\\" in entry or ".." in parts:
                    return [f"{name}: {entry}: not a plain path inside the package"]
            contents = {entry: z.read(entry) for entry in entries}
    except (zipfile.BadZipFile, OSError) as e:
        return [f"{name}: not a readable ZIP ({e})"]
    problems: list[str] = []
    if "plugin.json" not in contents:
        problems.append(f"{name}: plugin.json must be at the ZIP's root, not in a folder")
    if "README.md" in contents:
        problems.append(f"{name}: README.md does not belong in the upload")
    expected = build.zip_contents(root)
    stale = sorted(set(expected) ^ set(contents)) + sorted(n for n in set(expected) & set(contents)
                                                            if expected[n] != contents[n])
    if stale:
        shown = ", ".join(stale[:5]) + (f" and {len(stale) - 5} more" if len(stale) > 5 else "")
        problems.append(f"{name}: differs from what {root} builds now ({shown}); rebuild it with "
                        f"python3 .github/scripts/build_chatgpt_plugin.py {root} {zip_path}")
    with tempfile.TemporaryDirectory() as tmp:
        unpacked = Path(tmp)
        for entry, data in contents.items():
            path = unpacked / entry
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        problems += [f"{name}: {p}" for p in check(unpacked, submission=True)]
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("root", type=Path, help="the plugin folder, e.g. chatgpt")
    ap.add_argument("--zip", type=Path, help="also check this upload ZIP, made by build_chatgpt_plugin.py from the folder")
    args = ap.parse_args(argv)
    where, problems = args.root, check(args.root)
    if args.zip and not problems:
        where, problems = args.zip, check_zip(args.zip, args.root)
    if problems:
        print(f"{where}: {len(problems)} problem(s)")
        for p in problems:
            print("  - " + p)
        return 1
    print(f"{args.root}: passes OpenAI's documented package rules, in the form the desktop app loads")
    if args.zip:
        print(f"{args.zip}: passes them with the OAuth settings the portal needs; this is the file to upload")
    name, url = check_mcp(args.root, [])
    host = url.split("/")[2]
    # The hostname is an open decision, and the server's origin can never change once the plugin is published.
    print(f"MCP server: {name} at {url} (host {host}; it cannot change after publication)")
    gaps = not_ready(args.root)
    if gaps:
        print("not ready to submit:")
        for gap in gaps:
            print("  - " + gap)
    return 0


if __name__ == "__main__":
    sys.exit(main())
