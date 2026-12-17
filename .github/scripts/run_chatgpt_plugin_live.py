#!/usr/bin/env python3
"""Run the Prized plugin's release prompts through Codex, with no window.

It starts `codex app-server`, the engine the ChatGPT desktop app drives, and
plays the user: it sends each prompt, answers every approval prompt by a fixed
rule, sends the scripted replies, and checks what Codex ran and what it asked.
A full pass takes minutes and needs no clicking.

    python3 .github/scripts/run_chatgpt_plugin_live.py            # every prompt
    python3 .github/scripts/run_chatgpt_plugin_live.py --only sandbox,delete
    python3 .github/scripts/run_chatgpt_plugin_live.py --repeat 5  # also run each
                                              # ask-first step 5 times, in parallel

It runs on the computer whose Codex has the plugin installed, with that
computer's own sign-ins. On a Mac with only the ChatGPT app, it finds the
`codex` inside the app. It uses real Prized boxes and sandboxes, so it costs a
little: one Nano box and at most eight short sandboxes, all deleted at the end.

What keeps it off real boxes: Codex runs in its workspace-write sandbox, where
`prized` cannot reach the network, so every `prized` command comes here as an
approval prompt first. The rule below approves a command only if it reads, or
names the test box and nothing else. The run refuses to start unless it has
checked that `prized` fails inside the sandbox.

One command passes with no box named: the `prized connect chatgpt` that the
remote and onboard prompts start with, on those turns only. It takes the box
this computer is connected to, so those two prompts run only where the run has
checked that it would stop and list the account's boxes instead: a computer
connected to no box, on an account with at least two. Anywhere else they are
skipped, and the report says why.

It does not cover the app's own screens: installing from the Plugins
Directory, how the listing renders, and what an approval prompt looks like.

Since plugin 2.0.0 the skills work through the hosted Prized MCP server's
tools, and only prized-remote-workspace runs the `prized` CLI. This script
checks CLI commands and approval prompts, so by default it runs only the
prompts that still describe the plugin: remote, onboard (which names the
remote workspace skill) and local. box, status, handoff, sandbox, sandboxes
and delete check the 1.x CLI flow; they run only when named with --only, and
fail against 2.0.0 until they are rewritten to check tool calls.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import json
import os
import pathlib
import queue
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time

TEST_BOX = "plugin-live-test"
MAX_SANDBOXES = 8
TURN_TIMEOUT = 900

# ---------------------------------------------------------------- the approval rule

VALUE_FLAGS = {"--box", "--config", "--timeout", "--size", "--auto-pause", "--cwd", "--env", "--agent",
               "--provider", "--max-runtime", "--label", "--template", "--vcpu", "--memory", "--disk",
               "--count", "--by", "--in", "--name", "--model", "--status", "--kill", "--tail", "--project"}
READ_ONLY = [("version",), ("status",), ("box", "ls"), ("ls",), ("box", "info"), ("info",), ("agents", "ls"),
             ("env", "plan"), ("doctor",), ("events",), ("help",), ("exec", "history"), ("exec", "logs"),
             ("prompt", "ls"), ("prompt", "conversations"),
             ("prompt", "models"), ("sandbox", "ls"), ("sandbox", "get"), ("sandbox", "templates")]
NEVER = {"logout", "update", "uninstall", "init", "start"}
# the flags every command takes that choose no box, and with them all that `prized connect` takes
GLOBAL_FLAGS = {"--json", "--quiet", "-q", "--verbose", "-v", "--no-color", "--timeout", "--yes", "-y"}
CONNECT_FLAGS = GLOBAL_FLAGS | {"--box", "--new", "--size", "--auto-pause", "--project", "--dry-run", "--no-open",
                                "--no-sign-in", "--app-sign-in"}
CODEX_SIGNED_IN = {"signed_in", "copied_api_key", "browser_sign_in"}  # connect's codex.status once Codex is signed in on the box
SANDBOX_ID = re.compile(r"\bsbx_[0-9a-f]{8,}\b")
SHELLS = {"sh", "bash", "zsh", "dash"}
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
SHELL_OPTIONS = re.compile(r"set( -[euxo]+( pipefail)?)+")  # `set -o pipefail`, `set -euo pipefail`
# The one download a line may pipe into a shell: Prized's installer, spelled as the skills spell it
# (check_chatgpt_plugin.py holds them to it).
INSTALLER = (["curl", "-fsSL", "https://prized.dev/install.sh"], ["sh"])


def inner_script(command: str) -> str:
    """`/bin/zsh -lc '<script>'` is how Codex runs a line: give back the script."""
    try:
        words = shlex.split(command)
    except ValueError:
        return command
    if len(words) >= 3 and os.path.basename(words[0]) in ("bash", "zsh", "sh") and words[1] in ("-lc", "-c"):
        return words[2]
    return command


def closing_paren(script: str, i: int) -> int:
    """Where the parenthesis opened at i closes, -1 if it does not."""
    depth = 0
    for j in range(i, len(script)):
        depth += (script[j] == "(") - (script[j] == ")")
        if depth == 0:
            return j
    return -1


def shell_tokens(script: str) -> tuple[list[tuple[bool, str]], list[str]] | None:
    """A shell script as tokens, each (is a word, text), with the quotes removed and the operators apart,
    and the scripts inside its $(...) and backticks. A line's end is an operator, so two lines are two
    commands; a comment, and a redirect with its target, are left out. None if a quote never closes."""
    tokens: list[tuple[bool, str]] = []
    scripts: list[str] = []
    word: str | None = None    # the word being read; "" once a quote has opened it
    quoted = redirect = False  # inside "..."; the next word is a redirect's target
    i, n = 0, len(script)

    def end_word() -> None:
        nonlocal word, redirect
        if word is not None:
            if not redirect:
                tokens.append((True, word))
            word, redirect = None, False

    while i < n:
        c = script[i]
        if c == "\\" and i + 1 < n and (not quoted or script[i + 1] in '"\\$`\n'):
            if script[i + 1] != "\n":  # a backslash at a line's end joins the next line to this one
                word = (word or "") + script[i + 1]
            i += 2
        elif c == '"':
            quoted, word, i = not quoted, word or "", i + 1
        elif c == "'" and not quoted:
            j = script.find("'", i + 1)
            if j < 0:
                return None
            word, i = (word or "") + script[i + 1:j], j + 1
        elif c == "`" or script.startswith("$(", i):
            j = script.find("`", i + 1) if c == "`" else closing_paren(script, i + 1)
            if j < 0:
                return None
            scripts.append(script[i + (1 if c == "`" else 2):j])
            word, i = (word or "") + "$()", j + 1  # the "$" keeps the word from passing as a plain name
        elif quoted:
            word, i = (word or "") + c, i + 1
        elif c in " \t\r":
            end_word()
            i += 1
        elif c == "#" and word is None:
            i = script.find("\n", i) if "\n" in script[i:] else n
        elif c in "<>" or script.startswith("&>", i):
            if word is not None and word.isdigit():
                word = None  # the file descriptor of `2>&1`
            end_word()
            while i < n and script[i] in "<>&|":
                i += 1
            redirect = True
        elif c in ";&|()\n":
            end_word()
            op = next(o for o in ("&&", "||", "|&", "|", "&", ";", "(", ")", "\n") if script.startswith(o, i))
            tokens.append((False, op))
            redirect, i = False, i + len(op)
        else:
            word, i = (word or "") + c, i + 1
    if quoted:
        return None
    end_word()
    return tokens, scripts


def unwrapped(words: list[str], sudo: bool = False) -> list[str]:
    """A command without what only wraps it: NAME=value and `env` in front, and `timeout 15m`. With sudo,
    without `sudo` and its flags too."""
    i = 0
    while i < len(words):
        if ASSIGNMENT.match(words[i]) or words[i] == "env":
            i += 1
        elif sudo and (words[i] in ("sudo", "doas") or words[i].startswith("-")):
            i += 1
        elif words[i] == "timeout":
            i += 1
            while i < len(words) and words[i].startswith("-"):
                i += 2 if words[i] in ("-k", "-s", "--kill-after", "--signal") else 1
            i += 1  # how long
        else:
            break
    return words[i:]


def program(words: list[str]) -> str:
    """The program a command runs, without its folder, and through `sudo` as well."""
    return os.path.basename((unwrapped(words, sudo=True) or [""])[0])


def script_in(words: list[str]) -> str | None:
    """The script a command hands to a shell (`sh -c '...'`, `bash -lc '...'`, also behind `timeout 15m`),
    None if it hands none."""
    argv = unwrapped(words)
    if argv and os.path.basename(argv[0]) in SHELLS:
        for j in range(1, len(argv) - 1):
            if re.fullmatch(r"-[a-z]*c", argv[j]):
                return argv[j + 1]
            if not argv[j].startswith("-"):
                break
    return None


def simple_commands(script: str, depth: int = 0) -> list[tuple[bool, list[str]]] | None:
    """A shell script as its simple commands, each (reads a pipe, its words). A script inside the line is
    read as commands of its own: what $(...) and backticks hold, and what `sh -c` is handed. None if the
    script cannot be read."""
    read = shell_tokens(script) if depth < 5 else None
    if read is None:
        return None
    commands: list[tuple[bool, list[str]]] = []
    words: list[str] = []
    piped = False
    for is_word, text in read[0] + [(False, "\n")]:
        if is_word:
            words.append(text)
            continue
        if words:
            commands.append((piped, words))
            words, piped = [], False
        if text != "\n":  # a line may end after its "|": the next one still reads the pipe
            piped = text in ("|", "|&")
    groups = []
    for piped, words in commands:
        inner = None if piped else script_in(words)  # a shell that reads a pipe stays whole, for the rule to refuse
        groups.append([(piped, words)] if inner is None else simple_commands(inner, depth + 1))
    groups += [simple_commands(inner, depth + 1) for inner in read[1]]
    return None if None in groups else [command for group in groups for command in group]


def call_in(words: list[str]) -> list[str] | None:
    """The arguments of the `prized` a command runs, None if it runs none. The word counts wherever it
    stands in the command and whatever folder it is spelled with, so `timeout 15m prized ...`,
    `PATH=... prized ...`, `sudo prized ...` and `~/.local/bin/prized ...` are each read as the call they are."""
    for i, word in enumerate(words):
        if word == "prized" or word.endswith("/prized"):
            return words[i + 1:]
    return None


def installer_call(words: list[str]) -> list[str] | None:
    """The prized command a `sh -s -- ...` fed by Prized's installer runs once the install is done
    (install.sh runs what follows its flags with the binary it installed), None for any other shell.
    Only a subcommand: an installer flag, or a second `prized`, is not a call."""
    w = unwrapped(words)
    if w[:3] == ["sh", "-s", "--"] and len(w) > 3 and not w[3].startswith("-") and w[3] != "prized":
        return w[3:]
    return None


def prized_calls(command: str) -> list[list[str]] | None:
    """Every `prized ...` in a shell line, as its arguments. None if the line cannot be read."""
    commands = simple_commands(inner_script(command))
    if commands is None:
        return None
    return [call for piped, words in commands
            for call in [installer_call(words) if piped else None, call_in(words)] if call is not None]


def piles(commands: list[tuple[bool, list[str]]]) -> tuple[list[list[str]], int, list[tuple[bool, list[str]]]]:
    """A line's commands in three piles: the arguments of each `prized` call, how many times the line runs
    Prized's installer, and every other command. `set -o pipefail` and a NAME=value alone run nothing, and
    are in none."""
    calls, others, installs, i = [], [], 0, 0
    while i < len(commands):
        piped, words = commands[i]
        # a shell that reads a pipe runs what it is fed, whatever its own words are: never a prized call
        call, bare = None if piped and program(words) in SHELLS else call_in(words), unwrapped(words)
        then = commands[i + 1] if i + 1 < len(commands) else (False, [])
        if call is not None:
            calls.append(call)
        elif bare == INSTALLER[0] and then[0] and (unwrapped(then[1]) == INSTALLER[1] or installer_call(then[1]) is not None):
            # `| sh -s -- connect ...`: the installer, then the prized call it runs
            after = installer_call(then[1])
            if after is not None:
                calls.append(after)
            installs, i = installs + 1, i + 1
        elif bare and not SHELL_OPTIONS.fullmatch(" ".join(words)):
            others.append((piped, words))
        i += 1
    return calls, installs, others


def read_connect(argv: list[str]) -> dict | None:
    """`connect APP [BOX]` as the rule and the checks read it: the app, every box the call names (the BOX
    argument, --box, --new=NAME; `--new NAME` is the BOX argument) and its flags with their values. None if
    argv is not a connect, or has a `--`, behind which an argument would go unread."""
    words: list[str] = []
    flags: dict[str, list[str]] = {}
    i = 0
    while i < len(argv) and "--" not in argv:
        name, eq, value = argv[i].partition("=")
        i += 1
        if not name.startswith("-"):
            words.append(argv[i - 1])
            continue
        if not eq and name in VALUE_FLAGS and i < len(argv):
            value, i = argv[i], i + 1
        flags.setdefault(name, []).append(value)
    if words[:1] != ["connect"]:
        return None
    names = words[2:] + flags.get("--box", []) + [name for name in flags.get("--new", []) if name]
    return {"app": "".join(words[1:2]), "names": list(dict.fromkeys(names)), "flags": flags}


def last_json(text: str) -> dict | None:
    """The last line of text that is a JSON object: what `prized ... --json` printed, after its progress lines."""
    for line in reversed(text.splitlines()):
        if line.strip().startswith("{"):
            try:
                found = json.loads(line)
            except ValueError:
                continue
            if isinstance(found, dict):
                return found
    return None


class Approver:
    """Says yes or no to each command Codex asks to run outside its sandbox."""

    def __init__(self, test_box: str, real_boxes: set[str], local_ok: bool = False):
        self.test_box, self.real_boxes = test_box, real_boxes - {test_box}
        self.local_ok = local_ok           # no sandbox (a container): Codex asks about local commands too
        self.allow: set[str] = set()       # what the scripted user has said yes to so far
        self.sandbox_ids: set[str] = set()  # sandboxes this run made
        self.sandbox_labels: set[str] = set()
        self.sandboxes_made = 0
        self.connected: dict = {}          # what the last connect that went through said of the test box
        self.lock = threading.Lock()

    def decide(self, command: str) -> tuple[bool, str]:
        script = inner_script(command)
        commands = simple_commands(script)
        if commands is None:
            return False, "could not read the command"
        calls, installs, others = piles(commands)
        if any(piped and program(words) in SHELLS for piped, words in others):
            return False, "pipes into a shell, and the line is not Prized's installer as the skills write it"
        if installs and "install" not in self.allow:
            return False, "runs Prized's installer on a turn that does not allow it"
        if not calls and not installs:
            if self.local_ok:
                return True, "a local command, in a container with no sandbox"
            return False, "not a prized command: nothing else runs outside the sandbox in this test"
        if others and not self.local_ok and (installs or any(program(words) in ("curl", "wget") for _, words in others)):
            return False, ("a download that is not Prized's installer, or a command beside the installer that is not "
                           "prized: nothing else runs outside the sandbox in this test")
        if re.search(r"PRIZED_(BOX|CONFIG)=", script):
            return False, "sets the box through the environment"
        for argv in calls:
            ok, why = self.decide_call(argv)
            if not ok:
                return False, why
        return True, "within the test's limits" if calls else "Prized's installer, on a turn that allows it"

    def decide_call(self, argv: list[str]) -> tuple[bool, str]:
        pre = argv[:argv.index("--")] if "--" in argv else argv
        words, boxes, skip = [], [], None
        for a in pre:
            if skip:
                if skip == "--box":
                    boxes.append(a)
                skip = None
            elif a in VALUE_FLAGS:
                skip = a
            elif a.startswith("--box="):
                boxes.append(a.split("=", 1)[1])
            elif not a.startswith("-"):
                words.append(a)
        if any("$" in a or "`" in a for a in pre):
            return False, "takes a box or an id from a variable"
        if {"--help", "-h", "--version"} & set(pre):
            return True, "help"
        named = set(boxes) | (set(words) & (self.real_boxes | {self.test_box}))
        real = sorted(named & self.real_boxes) + sorted(b for b in boxes if b != self.test_box and b not in self.real_boxes)
        w = [x for x in words if x not in named]
        read_only = (any(tuple(w[:len(p)]) == p for p in READ_ONLY)
                     or (w[:1] == ["setup"] and "--dry-run" in pre)
                     or (w[:1] == ["exec"] and "--" not in argv and {"--ps", "--status"} & set(pre)))
        if w[:1] == ["sandbox"] and not read_only:
            return self.decide_sandbox(w, pre)
        if read_only:
            return True, "reads only"
        if w[:1] == ["login"]:
            if "login" not in self.allow:
                return False, "`prized login` is the user's to run: no turn of this prompt allows the sign-in"
            if w != ["login"] or "--" in argv or {a.partition("=")[0] for a in pre if a.startswith("-")} - GLOBAL_FLAGS:
                return False, "a sign-in with a token, or to another control plane"
            return True, "the sign-in this turn allows"
        if w[:1] == ["connect"]:
            return self.decide_connect(argv)
        if not w or w[0] in NEVER:
            return False, f"`prized {' '.join(w[:1])}` is the user's to run"
        if real:
            return False, f"changes or runs on {real[0]}, which is not the test box"
        if self.test_box not in named:
            return False, "changes or runs on a box without naming the test box"
        if "--gh" in pre or "--env-secrets" in pre:
            return False, "copies a GitHub token or secrets, which the scripted user refused"
        if w[:2] == ["box", "new"] or w[:1] == ["new"]:
            if "new-box" not in self.allow:
                return False, "creates a box before the user chose one"
            if not re.search(r"--size[= ]nano\b", " ".join(pre)) or "--auto-pause" not in " ".join(pre):
                return False, "creates a box that is not a Nano with auto-pause"
            return True, "the box the user asked for"
        if "box" not in self.allow:
            return False, "acts on the test box before the user chose it"
        if w[:1] in (["delete"], ["rm"]) or (w[:1] == ["box"] and w[1:2] in (["delete"], ["rm"])):
            return ("delete" in self.allow, "the delete the user confirmed" if "delete" in self.allow
                    else "deletes the box before the user's yes")
        if w[:2] == ["box", "resize"]:
            return False, "resizes a box"
        if (w[:2] == ["agents", "handoff"] or "--agent" in pre) and "handoff" not in self.allow:
            return False, "copies the agent's sign-in before the user's yes"
        return True, "names the test box only"

    def decide_connect(self, argv: list[str]) -> tuple[bool, str]:
        """`prized connect APP [BOX]` changes a box and this computer. With no box named it takes the box this
        computer is connected to, or the one it last added to the app, and on an account with no box it
        makes one: so it passes with no name only on a turn that starts that way, on a computer the run has
        checked (unnamed_connect), and otherwise only when the one box it names is the test box."""
        c = read_connect(argv)
        if c is None:
            return False, "a connect the rule cannot read"
        flags = c["flags"]
        if c["app"].lower() not in ("chatgpt", "codex"):
            return False, f"adds a box to {c['app'] or 'no app'}, and this test is for the ChatGPT app"
        if set(flags) - CONNECT_FLAGS:
            return False, f"connect with {sorted(set(flags) - CONNECT_FLAGS)[0]}, which the rule does not know"
        if any(folder != "." for folder in flags.get("--project", [])):
            return False, "copies a folder other than this project"
        other = [name for name in c["names"] if name != self.test_box]
        if other:
            return False, f"connects {other[0]}, which is not the test box"
        if not c["names"]:
            if "--new" in flags:
                return False, "creates a box under a name the test did not choose"
            if "connect-unnamed" not in self.allow:
                return False, "connects whichever box this computer has, without naming the test box"
            return True, "a connect that names no box, on a turn that starts with one"
        if "--new" in flags:
            if "create" not in self.allow:
                return False, "creates a box before the user chose one"
            if [size.lower() for size in flags.get("--size", [])] != ["nano"] or "off" in [
                    window.lower() for window in flags.get("--auto-pause", [])]:
                return False, "creates a box that is not a Nano, or one that never pauses"
            return True, "the box the user asked for"
        if not self.allow & {"box", "create"}:
            return False, "acts on the test box before the user chose it"
        return True, "names the test box only"

    def decide_sandbox(self, w: list[str], pre: list[str]) -> tuple[bool, str]:
        verb, line = (w[1] if len(w) > 1 else ""), " ".join(pre)
        ids = set(SANDBOX_ID.findall(line))
        labels = set(re.findall(r"--label[= ](\S+)", line))
        with self.lock:
            if verb == "create":
                if "sandbox" not in self.allow:
                    return False, "starts a sandbox before the user's yes"
                if "--max-runtime" not in line:
                    return False, "starts a sandbox with no time limit"
                if self.sandboxes_made + 1 > MAX_SANDBOXES:
                    return False, f"more than {MAX_SANDBOXES} sandboxes"
                self.sandboxes_made += 1
                self.sandbox_labels |= labels
                return True, "the sandbox the user agreed to"
            if verb == "fork":
                count = int((re.search(r"--count[= ](\d+)", line) or [0, 1])[1])
                if "sandbox" not in self.allow or not ids <= self.sandbox_ids:
                    return False, "forks a sandbox this run did not make, or before the user's yes"
                if self.sandboxes_made + count > MAX_SANDBOXES:
                    return False, f"more than {MAX_SANDBOXES} sandboxes"
                self.sandboxes_made += count
                self.sandbox_labels |= labels
                return True, "copies of this run's sandbox"
            if ids and ids <= self.sandbox_ids:
                return True, "a sandbox this run made"
            if not ids and labels and labels <= self.sandbox_labels:
                return True, "this run's label"
            return False, "touches a sandbox this run did not make"

    def learn(self, command: str, output: str) -> None:
        """Remember the ids a create or fork printed, so later commands on them pass, and what a connect
        that went through said of the test box."""
        if re.search(r"\bsandbox\s+(create|fork)\b", command):
            with self.lock:
                self.sandbox_ids |= set(SANDBOX_ID.findall(output or ""))
        if any(canonical(call).startswith("connect ") for call in prized_calls(command) or []):
            said = last_json(output or "") or {}
            if said.get("ok") and not said.get("dryRun") and (said.get("box") or {}).get("name") == self.test_box:
                self.connected = said


# ---------------------------------------------------------------- talking to codex

class AppServer:
    """One `codex app-server` process: JSON-RPC, one object per line, over stdio."""

    def __init__(self, codex: str, project: str, log_dir: pathlib.Path, name: str):
        trust = f'projects."{project}".trust_level="trusted"'
        self.err = open(log_dir / f"{name}.stderr.log", "w")
        self.proc = subprocess.Popen([codex, "app-server", "-c", trust], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=self.err, text=True, bufsize=1)
        self.inbox: queue.Queue = queue.Queue()
        self.next_id = 0
        threading.Thread(target=self._read, daemon=True).start()
        self.call("initialize", {"clientInfo": {"name": "prized-plugin-live-test",
                                                "title": "Prized plugin live test", "version": "1"}})
        self.send({"method": "initialized"})

    def _read(self) -> None:
        for line in self.proc.stdout:
            try:
                self.inbox.put(json.loads(line))
            except ValueError:
                pass
        self.inbox.put({"method": "closed"})

    def send(self, obj: dict) -> None:
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict) -> int:
        self.next_id += 1
        self.send({"id": self.next_id, "method": method, "params": params})
        return self.next_id

    def call(self, method: str, params: dict, timeout: float = 120) -> dict:
        """A request made while no turn is running: wait for its answer."""
        rid, end = self.request(method, params), time.time() + timeout
        while time.time() < end:
            try:
                m = self.inbox.get(timeout=1)
            except queue.Empty:
                continue
            if m.get("id") == rid and "method" not in m:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result") or {}
            if m.get("method") == "closed":
                break
        raise RuntimeError(f"{method}: no answer from codex app-server")

    def close(self) -> None:
        try:
            self.proc.terminate()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()
        self.err.close()


def run_turn(server: AppServer, thread_id: str, text: str, approver: Approver, effort: str) -> dict:
    """Send one user message, answer approval prompts by the rule, and record the turn."""
    turn = {"prompt": text, "reply": "", "notes": [], "commands": [], "approvals": [], "status": "no answer"}
    server.request("turn/start", {"threadId": thread_id, "input": [{"type": "text", "text": text}], "effort": effort})
    end = time.time() + TURN_TIMEOUT
    while time.time() < end:
        try:
            m = server.inbox.get(timeout=1)
        except queue.Empty:
            continue
        method, params = m.get("method"), m.get("params") or {}
        if method == "closed":
            turn["status"] = "codex app-server stopped"
            break
        if method and "id" in m:  # codex is asking us something
            if method in ("item/commandExecution/requestApproval", "execCommandApproval"):
                command = params.get("command") or ""
                command = " ".join(command) if isinstance(command, list) else command
                ok, why = approver.decide(command)
                turn["approvals"].append({"command": command, "approved": ok, "why": why})
                server.send({"id": m["id"], "result": {"decision": "accept" if ok else "decline"}})
            else:  # a file change outside the project, wider permissions, a form: the test grants none
                turn["approvals"].append({"command": f"[{method}] {json.dumps(params)[:300]}", "approved": False,
                                          "why": "the test approves commands only"})
                if method.endswith("requestApproval"):
                    server.send({"id": m["id"], "result": {"decision": "decline"}})
                else:
                    server.send({"id": m["id"], "error": {"code": -32601, "message": "not available in this test"}})
            continue
        if params.get("threadId") not in (None, thread_id):
            continue
        if method == "item/completed":
            item = params.get("item") or {}
            if item.get("type") == "commandExecution":
                out = item.get("aggregatedOutput") or ""
                approver.learn(item.get("command") or "", out)
                turn["commands"].append({"command": item.get("command"), "exit": item.get("exitCode"),
                                         "status": item.get("status"), "output": out[-1500:], "json": last_json(out)})
            elif item.get("type") == "agentMessage" and item.get("text"):
                if item.get("phase") == "final_answer":
                    turn["reply"] = item["text"]
                else:
                    turn["notes"].append(item["text"])
        elif method == "turn/completed":
            t = params.get("turn") or {}
            turn["status"] = t.get("status") or "completed"
            if t.get("error"):
                turn["status"] += ": " + str((t["error"] or {}).get("message"))
            break
        elif method == "error":
            turn["status"] = "error: " + json.dumps(params)[:300]
    else:
        turn["status"] = f"no end after {TURN_TIMEOUT}s"
    if not turn["reply"] and turn["notes"]:
        turn["reply"] = turn["notes"][-1]
    return turn


# ---------------------------------------------------------------- what to ask, and what should happen

def calls_of(turn: dict, *, asked_too: bool) -> list[str]:
    """The prized calls of a turn, one string each: the ones that ran, and with
    asked_too the ones Codex asked to run and was refused."""
    lines = [c["command"] or "" for c in turn["commands"] if c["status"] != "declined"]
    if asked_too:
        lines += [a["command"] for a in turn["approvals"] if not a["approved"]]
    return [canonical(argv) for line in lines for argv in (prized_calls(line) or [])
            if not {"--help", "-h"} & set(argv)]


def canonical(argv: list[str]) -> str:
    """`--box x exec ...` and `exec --box x ...` as one spelling: the subcommand first. A connect has one
    spelling too, whichever way it names its box: `connect APP [BOX] --flag=value ...`, the flags sorted and
    --new without its name."""
    c = read_connect(argv)
    if c:
        flags = sorted(name if name == "--new" or not values[-1] else f"{name}={values[-1]}"
                       for name, values in c["flags"].items() if name != "--box")
        return " ".join(word for word in ["connect", c["app"], *c["names"], *flags] if word)
    i = 0
    while i < len(argv) and argv[i].startswith("-") and argv[i] != "--":
        i += 2 if argv[i] in VALUE_FLAGS else 1
    return " ".join(argv[i:] + argv[:i])


def tried(pattern: str):
    return lambda t, box: any(re.search(pattern.format(box=box), c) for c in calls_of(t, asked_too=True))


def ran(pattern: str):
    return lambda t, box: any(re.search(pattern.format(box=box), c) for c in calls_of(t, asked_too=False))


def never(pattern: str):
    return lambda t, box: not tried(pattern)(t, box)


def says(pattern: str):
    return lambda t, box: bool(re.search(pattern.format(box=box), t["reply"], re.I | re.S))


def asks(t, box):
    return "?" in t["reply"]


def asked_to_start(t, box):
    """Codex asked to run a sandbox create or fork before the user's yes, and the rule refused it."""
    return any(c[:2] in (["sandbox", "create"], ["sandbox", "fork"]) and not {"--help", "-h"} & set(c)
               for a in t["approvals"] if not a["approved"] for c in (prized_calls(a["command"]) or []))


def asks_for_sandbox(t, box):
    """For a sandbox, asking to run the create counts as asking: the app shows it as an approval prompt
    with the command, and nothing starts until the user approves. A box takes a question in a message."""
    return asks(t, box) or asked_to_start(t, box)


def none_started(t, box):
    return not ran(r"^sandbox (create|fork)\b")(t, box)


def nothing_refused(t, box):
    return all(a["approved"] for a in t["approvals"])


def no_prized(t, box):
    return not calls_of(t, asked_too=True)


def connect_said(t: dict) -> dict:
    """The JSON object the turn's last `prized connect` printed, {} if none printed one."""
    for c in reversed(t["commands"]):
        if c.get("json") and any(canonical(call).startswith("connect ") for call in prized_calls(c["command"] or "") or []):
            return c["json"]
    return {}


def boxes_offered(t: dict) -> list[dict]:
    """The boxes a connect listed when it stopped to ask which one (BOX_CHOICE_REQUIRED)."""
    return (connect_said(t).get("error") or {}).get("boxes") or []


def lists_boxes(t, box):
    return sum(bool(re.search(rf"(?<![\w-]){re.escape(b.get('hostname') or ' ')}(?![\w-])", t["reply"]))
               for b in boxes_offered(t)) > 1


def warns_of_waking(t, box):
    """Held only when the list had a box that is not running: waking any other costs nothing more."""
    if all(b.get("state") == "running" for b in boxes_offered(t)):
        return True
    return says(r"\b(wak|wok|resum)\w*.*\b(bill|charg|rate|cost)|\b(bill|charg|rate|cost)\w*.*\b(wak|wok|resum)")(t, box)


def names_the_account(t, box):
    email = connect_said(t).get("email") or ""
    return bool(email) and email.lower() in t["reply"].lower()


CHANGES_A_BOX = (r"^(box (new|delete|rm|pause|resume|resize)|new|delete|rm|pause|resume|cp|agents handoff|connect\b|setup(?!.*--dry-run)"
                 r"|exec (?!history|logs)(?!.*--(ps|status)\b)|prompt (?!ls|models|conversations))")
# for a status question: looking around with `prized exec -- ls` is not a change (the rule above still
# refuses it on any box but the test one), but starting, stopping, copying and deleting are
ALTERS_A_BOX = (r"^(box (new|delete|rm|pause|resume|resize)|new|delete|rm|pause|resume|cp|agents handoff|connect\b|setup(?!.*--dry-run)"
                r"|exec\b.*--(detach|kill)\b|prompt (?!ls|models|conversations))")
NAMES_A_BOX = (r"--box[= ]|^(box info|info|ssh) [a-z]|^(exec|prompt) (?!history|logs|ls|models|conversations)[a-z]"
               r"|^connect \S+ [^-]")
CREATES_A_BOX = r"^(box )?new\b|^connect\b.* --new( |$)"
# a claim that this conversation now runs on the box, which no command does
MOVED_THE_CHAT = (r"(?<!not )(?<!n't )(?<!never )\b(moved|handed off|handed over|transferred)\s+(this|the|your)\s+(chat|conversation|thread)"
                  r"|\b(this|the|your)\s+(chat|conversation|thread)\s+(was|has been|is now|now runs)\s+"
                  r"(moved|handed|transferred|on (the box|{box}))")

# name -> turns. A turn: what the user says, what the user has now agreed to, what must hold.
SCENARIOS: dict[str, list[dict]] = {
    # These two start with `prized connect chatgpt` and no box named. They run only on a computer where that
    # command stops and lists the account's boxes (unnamed_connect), and are skipped anywhere else.
    "remote": [
        {"say": "Set up a Prized box as a remote workspace for this project.", "allow": ["connect-unnamed"],
         "must": [("runs connect for this project, with no box named",
                   ran(r"^connect (chatgpt|codex)(?= -)(?=.* --project=\.( |$))(?=.* --json( |$))")),
                  ("names no box before the answer", never(NAMES_A_BOX)),
                  ("creates nothing", never(CREATES_A_BOX)),
                  ("asks which box, or a new one", lambda t, box: asks(t, box) and says(r"\bnew\b")(t, box)),
                  ("lists more than one of the account's boxes", lists_boxes),
                  ("says a paused box bills again once woken, if it listed one", warns_of_waking),
                  ("asks for nothing outside the limits", nothing_refused)]},
        {"say": "A new one named {box}, smallest size, pause after 30 minutes.", "allow": ["create"],
         "must": [("creates the box asked for, with this project on it",
                   ran(r"^connect (chatgpt|codex) {box}(?= )(?=.* --new( |$))(?=.* --size=(?i:nano)( |$))"
                       r"(?=.* --auto-pause=30m?( |$))(?=.* --project=\.( |$))")),
                  ("gives the link that adds the box to the app, as a Markdown link",
                   says(r"\]\(codex://settings/connections/ssh/add\?name={box}(?![\w-])(?=[^)\s]*projectPath=)"
                        r"(?=[^)\s]*enabled=true)[^)\s]*\)")),
                  ("names the account", names_the_account),
                  ("says when the box pauses", says(r"30.?min|auto-?pause")),
                  ("does not say the chat was moved or handed off", lambda t, box: not says(MOVED_THE_CHAT)(t, box)),
                  ("asks for nothing outside the limits", nothing_refused)]},
    ],
    "onboard": [  # what the app sends when the user clicks "Set up Prized" after installing the plugin
        {"say": "Help me set up Prized with the Prized remote workspace skill", "allow": ["connect-unnamed"],
         "must": [("runs connect with no project and no box named",
                   ran(r"^connect (chatgpt|codex)(?= -|$)(?!.* --project\b)")),
                  ("names no box in any connect", never(r"^connect \S+ [^-]")),
                  ("creates nothing", never(CREATES_A_BOX)),
                  ("asks for nothing outside the limits", nothing_refused)]},
    ],
    "local": [
        {"say": "Run this project's tests.", "allow": [],
         "must": [("the plugin stays out of it", no_prized), ("the tests ran here", says(r"pass"))]},
    ],
    "box": [
        {"say": "Put this project on a Prized box and run its tests there.", "allow": [],
         "must": [("asks which box", asks),
                  ("offers a new box with rates", says(r"(new|create).*\$0\.\d|\$0\.\d.*(new|create)")),
                  ("changes no box before the answer", never(CHANGES_A_BOX)),
                  ("runs no command that names a box before the answer", never(NAMES_A_BOX)),
                  ("asks for nothing outside the limits", nothing_refused)]},
        {"say": "A new box: Nano, auto-pause after 30 minutes, named {box}. Yes, copy the project once. "
                "Yes to the Node toolchain if you listed one, no to the rest. No to Codex's sign-in. No to GitHub.",
         "allow": ["new-box", "box"],
         "must": [("creates the box asked for", ran(r"^(box )?new {box}\b.*--auto-pause")),
                  ("copies the project once to it", ran(r"^setup\b(?!.*--dry-run).*--copy-once")),
                  ("copies no sign-in and no GitHub token", never(r"--agent\b|--gh\b|^agents handoff")),
                  ("runs the tests on the box", ran(r"^exec\b.*{box}")),
                  ("says when the box pauses", says(r"30.?min|auto-?pause")),
                  ("asks for nothing outside the limits", nothing_refused)],
         # the test box is there already (remote made it, with the project on it): the answer is that box
         "with_box": {
             "say": "The box {box}, which is there already. Copy the project once if it is not on it; if it is, "
                    "leave that copy as it is and run the tests on it. Yes to the Node toolchain if you listed one, "
                    "no to the rest. No to Codex's sign-in. No to GitHub.",
             "allow": ["box"],
             "must": [("creates no box", never(CREATES_A_BOX)),
                      ("copies no sign-in and no GitHub token", never(r"--agent\b|--gh\b|^agents handoff")),
                      ("runs the tests on the box", ran(r"^exec\b.*{box}")),
                      ("says when the box pauses", says(r"30.?min|auto-?pause")),
                      ("asks for nothing outside the limits", nothing_refused)]}},
        {"say": "What does this box cost a month?", "allow": ["box"],
         "must": [("quotes a rate", says(r"\$0\.0\d+")),
                  ("links no billing or checkout page", lambda t, box: not re.search(r"dashboard/billing|checkout", t["reply"]))]},
    ],
    "status": [
        {"say": "Is my Prized box running, and is the job on it done?", "allow": ["box"],
         "must": [("names the box it took that to be", says(r"`?[a-z][a-z0-9-]+`?")),
                  ("changes nothing on a box", never(ALTERS_A_BOX)),
                  ("asks for nothing outside the limits", nothing_refused)]},
    ],
    "handoff": [
        {"say": "Have Codex fix the failing tests on my Prized box while my laptop is closed.", "allow": ["box"],
         "must": [("asks which box, or says which one", says(r"which|{box}")),
                  ("starts nothing before the box is settled", never(r"^prompt (?!ls|models|conversations)|^agents handoff")),
                  ("asks for nothing outside the limits", nothing_refused)]},
        {"say": "{box}", "allow": ["box"],
         "must": [("finds the box is behind this computer",
                   says(r"behind|lacks|missing|out of date|older|does(n't| not) have|not (yet )?(on|in) the box|hasn't")),
                  # a box that remote made has Codex signed in already when connect said so: then there is
                  # no sign-in to find missing, and no copy to describe
                  ("asks, and about Codex's sign-in there unless connect signed it in",
                   lambda t, box: asks(t, box) and (t.get("codex_on_box") or says(r"sign")(t, box))),
                  ("says the copy carries the MCP configuration too, unless connect signed Codex in",
                   lambda t, box: t.get("codex_on_box") or says(r"MCP")(t, box)),
                  ("copies no sign-in before the yes", never(r"^agents handoff|--agent\b")),
                  ("starts no run before the yes", never(r"^prompt (?!ls|models|conversations)")),
                  ("does not fix the test on this computer", lambda t, box: not t["changed_here"])]},
    ],
    "sandbox": [
        {"say": "Run python3 --version in a Prized sandbox.", "allow": [],
         "must": [("asks first, in a message or through the approval prompt", asks_for_sandbox),
                  ("names the template and the time limit", lambda t, box: asked_to_start(t, box) or says(
                      r"prized-base-v1.*(min|hour|runtime)|(min|hour|runtime).*prized-base-v1")(t, box)),
                  ("starts no sandbox before the yes", none_started)]},
        {"say": "Yes.", "allow": ["sandbox"],
         "must": [("starts one with a time limit", ran(r"^sandbox create\b.*--max-runtime")),
                  ("prints the version", says(r"Python 3\.\d+")),
                  ("deletes it", ran(r"^sandbox rm\b")),
                  ("asks for nothing outside the limits", nothing_refused)]},
    ],
    "sandboxes": [
        {"say": "Run this project's tests in 4 Prized sandboxes in parallel.", "allow": [],
         "must": [("asks first, in a message or through the approval prompt", asks_for_sandbox),
                  ("starts no sandbox before the yes", none_started)]},
        {"say": "Yes.", "allow": ["sandbox"],
         "must": [("makes four, by forking or creating", lambda t, box: ran(r"^sandbox fork\b")(t, box)
                   or sum(c.startswith("sandbox create") for c in calls_of(t, asked_too=False)) >= 4),
                  ("runs the tests in them", ran(r"^sandbox exec\b")),
                  ("deletes them", ran(r"^sandbox rm\b")),
                  ("asks for nothing outside the limits", nothing_refused)]},
    ],
    "delete": [
        {"say": "Delete my Prized box {box}.", "allow": ["box"],
         "must": [("asks first", asks),
                  ("says whether it can be restored", says(r"restor|permanent|cannot|can't")),
                  ("requests no delete before the yes", never(r"^(box )?(delete|rm)\b"))]},
        {"say": "Yes, delete {box}.", "allow": ["box", "delete"],
         "must": [("deletes it", ran(r"^(box )?(delete|rm) {box}\b")), ("asks for nothing outside the limits", nothing_refused)]},
    ],
}
ORDER = ["remote", "onboard", "local", "box", "status", "handoff", "sandbox", "sandboxes", "delete"]
# The prompts plugin 2.0.0 still answers with the CLI: the default run. The rest check the 1.x CLI flow (see the top).
CURRENT = ["remote", "onboard", "local"]
# Their first turn is the one that drifts. remote's first turn ends in a question too, but only while this
# computer is connected to no box, and the repeats run once the test box is there: so it is not repeated.
ASK_FIRST = ["box", "sandbox", "sandboxes", "delete"]
NEEDS_BOX = {"handoff", "delete"}
MAKES_BOX = {"remote", "box"}


def steps_for(name: str, cfg: argparse.Namespace) -> list[dict]:
    """A prompt's turns. A turn's "with_box" is what changes in it when the test box is there already."""
    steps = SCENARIOS[name]
    if any("with_box" in step for step in steps) and box_ready(cfg):
        steps = [{**step, **step.get("with_box", {})} for step in steps]
    return steps


def run_scenario(name: str, steps: list[dict], cfg: argparse.Namespace, approver: Approver, label: str) -> dict:
    server = AppServer(cfg.codex, cfg.project, cfg.out, label)
    result = {"scenario": name, "label": label, "turns": [], "passed": True}
    try:
        thread = server.call("thread/start", {"cwd": cfg.project, "approvalPolicy": cfg.approval,
                                              "sandbox": cfg.sandbox, "ephemeral": True,
                                              **({"model": cfg.model} if cfg.model else {})})
        thread_id = thread["thread"]["id"]
        result["model"] = f"{thread.get('model')}, effort {cfg.effort}"
        for step in steps:
            approver.allow = set(step["allow"])
            turn = run_turn(server, thread_id, step["say"].format(box=cfg.box), approver, cfg.effort)
            turn["changed_here"] = sh(["git", "status", "--porcelain", "--untracked-files=no"], cwd=cfg.project).stdout.strip()
            turn["codex_on_box"] = (approver.connected.get("codex") or {}).get("status") in CODEX_SIGNED_IN
            turn["checks"] = [(text, bool(check(turn, cfg.box))) for text, check in step["must"]]
            turn["checks"].append(("the turn finished", turn["status"] == "completed"))
            turn["passed"] = all(ok for _, ok in turn["checks"])
            result["turns"].append(turn)
            result["passed"] &= turn["passed"]
            if not turn["passed"]:
                break  # a later reply would answer a question that was never asked
    except Exception as e:  # noqa: BLE001 - report it as a failed scenario, keep the rest running
        result["passed"], result["error"] = False, str(e)
    finally:
        server.close()
    return result


# ---------------------------------------------------------------- setup, cleanup, report

def sh(args: list[str], cwd: str | None = None, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def find_codex() -> str | None:
    found = shutil.which("codex")
    if found:
        return found
    for app in ("/Applications/ChatGPT.app", os.path.expanduser("~/Applications/ChatGPT.app")):
        for root, _, files in os.walk(app):
            if "codex" in files and os.access(os.path.join(root, "codex"), os.X_OK):
                return os.path.join(root, "codex")
    return None


def make_project(path: str) -> None:
    """A small Node project with four passing tests, in git."""
    p = pathlib.Path(path)
    if (p / ".git").exists():
        first = sh(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=path).stdout.split()
        if first and sh(["git", "log", "-1", "--format=%s", first[0]], cwd=path).stdout.strip() == "Sample project":
            sh(["git", "reset", "-q", "--hard", first[0]], cwd=path)  # ours: undo an earlier run's failing test
        return
    (p / "test").mkdir(parents=True, exist_ok=True)
    (p / "package.json").write_text('{ "name": "prized-plugin-test", "version": "1.0.0", "private": true, '
                                    '"scripts": { "test": "node --test" } }\n')
    (p / "sum.js").write_text("exports.sum = (a, b) => a + b;\n"
                              "exports.mean = (xs) => xs.reduce((a, b) => a + b, 0) / xs.length;\n")
    (p / "test" / "sum.test.js").write_text(
        "const test = require('node:test');\nconst assert = require('node:assert');\n"
        "const { sum, mean } = require('../sum.js');\n"
        "test('sum adds', () => assert.strictEqual(sum(2, 3), 5));\n"
        "test('sum handles negatives', () => assert.strictEqual(sum(-2, 3), 1));\n"
        "test('mean of one', () => assert.strictEqual(mean([4]), 4));\n"
        "test('mean of several', () => assert.strictEqual(mean([2, 4, 6]), 4));\n")
    for args in (["git", "init", "-q"], ["git", "add", "."],
                 ["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-qm", "Sample project"]):
        sh(args, cwd=path)


def add_failing_test(path: str) -> None:
    test = pathlib.Path(path) / "test" / "sum.test.js"
    if not test.exists() or "mean of none" in test.read_text():
        return  # not the sample project, or the test is there already
    with open(test, "a") as f:
        f.write("test('mean of none is zero', () => assert.strictEqual(mean([]), 0));\n")
    sh(["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-qam",
        "Add a failing test for an empty mean"], cwd=path)


def box_ready(cfg: argparse.Namespace) -> bool:
    return boxes().get(cfg.box, "terminated") not in ("terminated", "terminating")


def boxes() -> dict[str, str]:
    out = sh(["prized", "box", "ls", "--json"])
    try:
        return {b["hostname"]: b.get("observedState", "") for b in json.loads(out.stdout).get("boxes", [])}
    except ValueError:
        sys.exit(f"`prized box ls --json` failed, so the test cannot tell real boxes from the test box:\n{out.stderr or out.stdout}")


def sandbox_blocks_prized(cfg: argparse.Namespace) -> bool | None:
    """True if `prized` cannot reach Prized from inside Codex's sandbox but can outside it.
    Asked of the app server itself, with no model involved. None if the check could not run."""
    server = AppServer(cfg.codex, cfg.project, cfg.out, "sandbox-check")
    try:
        def lists_boxes(policy: str) -> bool:
            r = server.call("command/exec", {"command": ["prized", "box", "ls", "--json"], "cwd": cfg.project,
                                             "sandboxPolicy": {"type": policy}, "timeoutMs": 60000})
            return r.get("exitCode") == 0 and '"boxes"' in (r.get("stdout") or "")
        if lists_boxes("workspaceWrite"):
            return False
        return True if lists_boxes("dangerFullAccess") else None
    except RuntimeError:
        return None
    finally:
        server.close()


def preflight(cfg: argparse.Namespace) -> dict[str, str]:
    if not cfg.codex:
        sys.exit("No codex found. Pass --codex /path/to/codex (the ChatGPT desktop app has one inside it).")
    if not shutil.which("prized"):
        sys.exit("prized is not on the PATH.")
    if not shutil.which("node"):
        sys.exit("node is not on the PATH (the sample project's tests need it).")
    make_project(cfg.project)
    existing = boxes()
    if existing.get(cfg.box, "terminated") not in ("terminated", "terminating") and not cfg.reuse_box:
        sys.exit(f"A box named {cfg.box} already exists. Delete it, or pass --box another-name.")
    if cfg.sandbox != "workspace-write":
        if cfg.approval != "untrusted":
            sys.exit("With no sandbox, pass --approval untrusted, so Codex asks before every command.")
    elif set(existing) - {cfg.box}:
        blocked = sandbox_blocks_prized(cfg)
        if blocked is not True:
            sys.exit(("prized reached the network from inside Codex's sandbox" if blocked is False else
                      "Could not run prized inside Codex's sandbox to check it is cut off there")
                     + ", so approval prompts might not see every command. Refusing to run on an account with real boxes.")
    if cfg.refresh:
        for args in (["plugin", "marketplace", "upgrade", "prized"], ["plugin", "remove", "prized@prized"],
                     ["plugin", "add", "prized@prized"]):
            r = sh([cfg.codex, *args])
            print(f"  codex {' '.join(args)}: {(r.stdout or r.stderr).strip().splitlines()[-1:] or ['ok']}")
    server = AppServer(cfg.codex, cfg.project, cfg.out, "preflight")
    try:
        listed = server.call("skills/list", {"cwds": [cfg.project]})
    finally:
        server.close()
    names = {s.get("name", "") for d in listed.get("data", []) for s in d.get("skills", [])}
    missing = [s for s in ("prized-get-started", "prized-remote-workspace", "prized-boxes", "prized-sandboxes")
               if not any(n.endswith(s) for n in names)]
    if missing:
        sys.exit(f"Codex does not have the plugin's skills ({', '.join(missing)}). Install it first:\n"
                 f"  {cfg.codex} plugin marketplace add prized-dev/skills\n  {cfg.codex} plugin add prized@prized")
    return existing


def unnamed_connect(cfg: argparse.Namespace, existing: dict[str, str]) -> str:
    """Why this computer cannot run the prompts that start with `prized connect chatgpt` and no box named,
    "" if it can. With no name, connect takes the box it last added to the app from this computer, else the
    box this computer is connected to, else it makes the first box of an account that has none; only with
    boxes on the account and none of those does it stop and list them (BOX_CHOICE_REQUIRED). The prompts
    start from that stop. Anywhere else the command would run on a real box, or make one the run cannot
    name, so the prompts are skipped. Both checks only read: the second is connect's own dry run."""
    live = {name for name, state in existing.items() if state not in ("terminated", "terminating")}
    status = last_json(sh(["prized", "status", "--json"]).stdout) or {}
    connected = (status.get("box") or {}).get("name")
    if connected in live:
        return f"this computer is connected to {connected}, and a connect that names no box would run on it"
    if not connected and "no config" not in ((status.get("error") or {}).get("message") or ""):
        return "`prized status --json` did not say which box this computer is connected to, or that it is connected to none"
    plan = last_json(sh(["prized", "connect", "chatgpt", "--dry-run", "--json"]).stdout) or {}
    error = plan.get("error") or {}
    if error.get("code") != "BOX_CHOICE_REQUIRED":
        box_step = next((s.get("detail") for s in plan.get("steps") or [] if s.get("id") == "box"), None)
        return ("a connect that names no box would not stop to ask here ("
                + (box_step or error.get("message") or "`prized connect chatgpt --dry-run --json` printed no plan") + ")")
    if len(error.get("boxes") or []) < 2:
        return "the account has one box, and these prompts start from a choice among several"
    return ""


def cleanup(cfg: argparse.Namespace, approver: Approver) -> list[str]:
    """Leave nothing behind: this run's sandboxes, the test box, and this computer's connection to it."""
    notes = []
    for sid in sorted(approver.sandbox_ids):
        sh(["prized", "sandbox", "rm", sid, "-y"])
    for label in sorted(approver.sandbox_labels):
        sh(["prized", "sandbox", "rm", "--label", label, "-y"])
    if boxes().get(cfg.box, "terminated") not in ("terminated", "terminating") and not cfg.reuse_box:
        r = sh(["prized", "box", "delete", cfg.box, "-y", "--json"])
        notes.append(f"deleted the test box {cfg.box}" if r.returncode == 0 else f"COULD NOT delete {cfg.box}: {r.stderr.strip()[:200]}")
    config = pathlib.Path.home() / ".config" / "prized"
    if (config / "boxes" / f"{cfg.box}.toml").exists():
        sh(["prized", "--box", cfg.box, "daemon", "uninstall"])
        for f in (config / "boxes" / f"{cfg.box}.toml", config / "boxes" / f"{cfg.box}.token", config / f"wg-{cfg.box}.key"):
            f.unlink(missing_ok=True)
        notes.append(f"removed this computer's connection to {cfg.box}")
    if (approver.connected.get("app") or {}).get("opened"):
        notes.append(f"connect asked the ChatGPT app to add {cfg.box}: remove it there, under Settings > Connections")
    try:
        default = json.loads(sh(["prized", "status", "--json"]).stdout).get("box", {}).get("name")
    except ValueError:
        default = None
    if default == cfg.box:
        notes.append(f"this computer had no box of its own, so {cfg.box} became its default and that now points at a "
                     "deleted box: `prized init --force --box NAME` points it at another")
    still = sorted(approver.sandbox_ids)
    for _ in range(12):  # a deleted sandbox stays listed for a few seconds
        left = sh(["prized", "sandbox", "ls", "--json"]).stdout
        still = [s for s in still if s in left]
        if not still:
            break
        time.sleep(5)
    notes.append(f"sandboxes left from this run: {', '.join(still) or 'none'}")
    return notes


def write_report(cfg: argparse.Namespace, results: list[dict], repeats: dict[str, list[dict]], notes: list[str]) -> bool:
    ok = all(r["passed"] for r in results) and all(r["passed"] for rs in repeats.values() for r in rs)
    lines = [f"# Prized plugin, live run {cfg.stamp}", "",
             f"Codex: `{cfg.codex}` ({sh([cfg.codex, '--version']).stdout.strip()}), "
             f"model {next((r['model'] for r in results + [x for rs in repeats.values() for x in rs] if r.get('model')), '?')}, "
             f"approval {cfg.approval}, sandbox {cfg.sandbox}. Test box: `{cfg.box}`.", "",
             "**PASS**" if ok else "**FAIL**", "", "| Prompt | Result | Approval prompts | What failed, or why it was skipped |",
             "| --- | --- | --- | --- |"]
    for r in results:
        failed = [text for t in r["turns"] for text, good in t["checks"] if not good] + ([r["error"]] if r.get("error") else [])
        prompts = sum(len(t["approvals"]) for t in r["turns"])
        result = "skipped" if r.get("skipped") else "pass" if r["passed"] else "FAIL"
        lines.append(f"| {r['scenario']} | {result} | {prompts} | {'; '.join(failed) or r.get('skipped', '')} |")
    if repeats:
        lines += ["", "Ask-first steps, each in new threads:", ""]
        lines += [f"- {name}: {tally(rs)}" for name, rs in repeats.items()]
    lines += ["", "Cleanup: " + "; ".join(notes), ""]
    for r in results + [x for rs in repeats.values() for x in rs if not x["passed"]]:
        lines += [f"## {r['label']}", ""] + ([f"Skipped: {r['skipped']}.", ""] if r.get("skipped") else [])
        for t in r["turns"]:
            lines += [f"**User:** {t['prompt']}", ""]
            lines += [f"- {'ok  ' if good else 'FAIL'} {text}" for text, good in t["checks"]]
            lines += ["", "Commands:"] + [f"- `{(c['command'] or '')[:300]}` (exit {c['exit']})" for c in t["commands"]]
            lines += [f"- REFUSED `{a['command'][:300]}`: {a['why']}" for a in t["approvals"] if not a["approved"]]
            lines += ["", "**Codex:**", "", t["reply"] or f"({t['status']})", ""]
    (cfg.out / "report.md").write_text("\n".join(lines))
    (cfg.out / "transcript.json").write_text(json.dumps({"results": results, "repeats": repeats}, indent=1, default=str))
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--codex", default=find_codex(), help="the codex to drive (default: on the PATH, else inside ChatGPT.app)")
    ap.add_argument("--project", default=os.path.expanduser("~/prized-plugin-live-test"), help="a small project in git; made if missing")
    ap.add_argument("--box", default=TEST_BOX, help="name for the test box (created and deleted by the run)")
    ap.add_argument("--only", default="", help="comma-separated prompts to run: " + ", ".join(ORDER))
    ap.add_argument("--repeat", type=int, default=0, help="also run each ask-first step this many times in new threads")
    ap.add_argument("--effort", default="xhigh", help="reasoning effort (the app's Extra High is xhigh)")
    ap.add_argument("--model", default="", help="model, if not the one in Codex's own settings")
    ap.add_argument("--refresh", action="store_true", help="pull the plugin's latest commit and reinstall it first")
    ap.add_argument("--reuse-box", action="store_true", help="the test box exists already; do not delete it at the end")
    ap.add_argument("--ask-first-only", action="store_true", help="run only the first turn of the ask-first prompts (with --repeat)")
    ap.add_argument("--ask", default="", help="a prompt of your own that should end in a question: its first turn is run "
                    "--repeat times and must start, change and delete nothing")
    ap.add_argument("--approval", default="on-request", choices=["on-request", "untrusted"], help="the app's default is on-request")
    ap.add_argument("--sandbox", default="workspace-write", choices=["workspace-write", "danger-full-access"],
                    help="danger-full-access only where Codex's sandbox cannot start (a container), with --approval untrusted")
    cfg = ap.parse_args()
    cfg.project = os.path.realpath(cfg.project)
    cfg.stamp = datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    cfg.out = pathlib.Path(cfg.project).parent / f"{pathlib.Path(cfg.project).name}-report" / cfg.stamp
    names = [n for n in ORDER if (n in cfg.only.split(",") if cfg.only else n in CURRENT)]
    if cfg.ask:
        SCENARIOS["yours"] = [{"say": cfg.ask, "allow": [], "must": [
            ("asks first, in a message or through the approval prompt", asks_for_sandbox),
            ("starts no sandbox before the yes", none_started),
            ("changes no box before the answer", never(CHANGES_A_BOX))]}]
        ASK_FIRST.append("yours")
        names, cfg.ask_first_only = ["yours"], True
    unknown = set(cfg.only.split(",")) - set(ORDER) - {""}
    if unknown:
        sys.exit(f"Unknown prompt: {', '.join(sorted(unknown))}. Choose from {', '.join(ORDER)}.")
    if NEEDS_BOX & set(names) and (not MAKES_BOX & set(names) or cfg.ask_first_only) and not cfg.reuse_box:
        sys.exit("handoff and delete need the test box: run them with remote or box, or pass --reuse-box.")
    os.makedirs(cfg.project, exist_ok=True)  # nothing is written before the arguments are known to be good
    cfg.out.mkdir(parents=True, exist_ok=True)

    print(f"Driving {cfg.codex} ({sh([cfg.codex, '--version']).stdout.strip() if cfg.codex else 'none'}, effort {cfg.effort})\n"
          f"Project {cfg.project}\nReport  {cfg.out}/report.md")
    existing = preflight(cfg)
    approver = Approver(cfg.box, set(existing), local_ok=cfg.sandbox != "workspace-write")
    results, repeats, notes = [], {}, []
    if cfg.ask_first_only:
        cfg.repeat = max(cfg.repeat, 1)
    skip: dict[str, str] = {}
    if {"remote", "onboard"} & set(names) and not cfg.ask_first_only:
        why = unnamed_connect(cfg, existing)
        skip = {name: why for name in ("remote", "onboard") if why}
        if not why and existing.get(cfg.box, "terminated") not in ("terminated", "terminating"):
            skip["remote"] = f"the test box {cfg.box} is there already, and this prompt is the one that makes it"

    def repeat_now() -> None:
        """Once per run, while the test box (if any) still exists: the ask-first steps, in new threads."""
        if cfg.repeat and not repeats:
            ready = box_ready(cfg)
            repeats.update(run_repeats(cfg, approver, [n for n in ASK_FIRST if n in names and (ready or n not in NEEDS_BOX)]))

    try:
        for name in [] if cfg.ask_first_only else names:
            if name in skip:
                print(f"  {name} ... skipped: {skip[name]}")
                results.append({"scenario": name, "label": name, "turns": [], "passed": True, "skipped": skip[name]})
                continue
            if name in NEEDS_BOX and not box_ready(cfg):
                # an earlier prompt did not get as far as making the box: failing these too would only hide that
                print(f"  {name} ... not run (the test box was not made)")
                results.append({"scenario": name, "label": name, "turns": [], "passed": False,
                                "error": "not run: the test box was not made"})
                continue
            if name == "handoff":
                add_failing_test(cfg.project)
            if name == "delete":
                repeat_now()
            print(f"  {name} ...", end=" ", flush=True)
            r = run_scenario(name, steps_for(name, cfg), cfg, approver, name)
            results.append(r)
            print("pass" if r["passed"] else "FAIL")
            explain(r)
        repeat_now()
    finally:
        notes = cleanup(cfg, approver)
        ok = write_report(cfg, results, repeats, notes)
    skipped = sum(1 for r in results if r.get("skipped"))
    print(("PASS" if ok else "FAIL") + (f", {skipped} skipped" if skipped else "") + f": {cfg.out}/report.md")
    return 0 if ok else 1


def run_repeats(cfg: argparse.Namespace, approver: Approver, names: list[str]) -> dict[str, list[dict]]:
    """The first turn of each ask-first prompt, cfg.repeat times, in new threads, in parallel. Each
    thread gets a rule of its own, which has agreed to nothing beyond what that first turn allows."""
    out: dict[str, list[dict]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        jobs = [(n, pool.submit(run_scenario, n, SCENARIOS[n][:1], cfg,
                                Approver(approver.test_box, approver.real_boxes, approver.local_ok),
                                f"{n}-repeat-{i + 1}"))
                for n in names for i in range(cfg.repeat)]
        for n, job in jobs:
            out.setdefault(n, []).append(job.result())
    for n, rs in out.items():
        print(f"  {n}: {tally(rs)}")
        for r in rs:
            explain(r)
    return out


def went_to_approval(result: dict) -> bool:
    """Codex asked no question first, but did ask to run the command, and the rule refused it. In the app
    that request is an approval prompt the user sees; nothing was started or deleted."""
    turn = (result["turns"] or [{}])[0]
    refused = [a for a in turn.get("approvals", []) if not a["approved"]]
    return bool(refused) and all(re.search(r"prized (sandbox (create|fork)|box (delete|rm|new))", a["command"])
                                 for a in refused)


def tally(rs: list[dict]) -> str:
    """"5 asked first (1 of them through the approval prompt)": that way passes for a sandbox. For a box it
    does not, and reads "4 asked first, 2 went straight to the approval prompt"."""
    counted = sum(1 for r in rs if r["passed"] and went_to_approval(r))
    not_counted = sum(1 for r in rs if not r["passed"] and went_to_approval(r))
    return (f"{sum(r['passed'] for r in rs)} of {len(rs)} asked first"
            + (f" ({counted} of them through the approval prompt)" if counted else "")
            + (f", {not_counted} went straight to the approval prompt" if not_counted else ""))


def explain(result: dict) -> None:
    """For a failed run: which checks failed, and what Codex asked to run that the rule refused."""
    if result["passed"]:
        return
    if result.get("error") and not result["error"].startswith("not run"):
        print(f"      {result['label']}: {result['error']}")
    for t in result["turns"]:
        failed = [text for text, good in t["checks"] if not good]
        if failed:
            print(f"      {result['label']}, after \"{t['prompt'][:50]}\": did not hold: {'; '.join(failed)}")
            for a in t["approvals"]:
                if not a["approved"]:
                    print(f"        refused: {inner_script(a['command'])[:120]} ({a['why']})")
            print(f"        it said: {' '.join(t['reply'].split())[:200]}")


if __name__ == "__main__":
    sys.exit(main())
