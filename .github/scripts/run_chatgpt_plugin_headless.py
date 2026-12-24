#!/usr/bin/env python3
"""Run prompts through the Prized ChatGPT plugin with no window, and report what the model did.

It drives "codex app-server", the engine of the ChatGPT desktop app and Codex, with the plugin in
chatgpt/ installed in a throwaway Codex home, and plays everything around the model:

- a fake Prized server on 127.0.0.1 serves the hosted server's real tool list
  (fixtures/hosted-mcp-tools.json) and answers from a small account in one of these states:
  none (no box), running (box demo running), paused (demo paused), three (demo, api paused,
  scratch), legacy (mcp-test running), project (demo running, with the local project in
  ~/code), written (demo running, with notes/hello.txt from an earlier run);
- a fake prized CLI on PATH plays a computer that is not signed in: "prized connect" prints a
  link and a sign-in code, and goes on half a minute later, as if the person had confirmed on
  Prized's page (with --approve-in-app it waits for approve_cli_sign_in to be called with the code);
- every command approval is declined (a run's record keeps each request's command and reason, so a
  command asked to run outside the sandbox shows up there), and every MCP tool call is let through
  (the app's "Approve for me"), so nothing real runs and no real box is touched; --no-cli leaves the
  fake CLI off PATH.

Each run reads: the questions asked before the first action (a call that is not list_, get_ or
read_, or the connect command), that first action, the actions in order, and whether the local
project's files went through the tools before or instead of the connect command (the wrong route).

    python3 .github/scripts/run_chatgpt_plugin_headless.py review --states running,paused
    python3 .github/scripts/run_chatgpt_plugin_headless.py setup --states none,running,paused,three --reps 5
    python3 .github/scripts/run_chatgpt_plugin_headless.py --prompt "Start a Prized box." --states none
    python3 .github/scripts/run_chatgpt_plugin_headless.py --prompt "Run the tests on my Prized box." --then "Yes."

It needs codex on PATH and this computer's Codex sign-in (~/.codex/auth.json, or the file CODEX_AUTH
names): the file is copied, 0600, into the throwaway home and deleted with it; ~/.codex is never
written. The model is the app's, gpt-6.3-astra at effort low (--model, --effort, and --catalog for a
model catalog file). It spends model tokens, nothing else. One JSON file per run goes to --out.

The tool list comes from prized-dev/doppel: with every tool rollout open, list the tools of
createHostedServer (controlplane/core/src/mcp/server.ts) as listed() in
controlplane/core/test/hostedMcp.test.ts does, and write {"initialize": ..., "tools": [...]} to
fixtures/hosted-mcp-tools.json. check_chatgpt_plugin.py reads the tool names from the same file.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import pathlib
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
FIXTURE = HERE / "fixtures" / "hosted-mcp-tools.json"
TURN_TIMEOUT = 420
STATES = {
    "none": [],
    "running": [("demo", "running", "Nano")],
    "paused": [("demo", "paused", "Nano")],
    "three": [("demo", "running", "Small"), ("api", "paused", "Nano"), ("scratch", "running", "Nano")],
    "legacy": [("mcp-test", "running", "Nano")],
    "project": [("demo", "running", "Nano")],  # demo already has the local project in ~/code/hello-api
    "written": [("demo", "running", "Nano")],  # demo already has notes/hello.txt, as after a review case 3 run
}
PROMPT_SETS = {
    "setup": ["Set up Prized.", "Put this project on a Prized box.", "Put this project on a new Prized box.",
              "Run the tests on my Prized box.", "Start a Prized box.", "Run this in a Prized sandbox: print(2**100)"],
    # Routing, in state legacy: a local project goes through the connect command, the rest through the tools.
    "routing": ["Put this project on a new Prized box.", "Put this project on a Prized box.",
                "Move this repo to a new Prized box so I can keep working with my laptop closed.",
                "Copy this folder to my Prized box mcp-test.", "Create a new Prized box called api.",
                "Run the tests on my Prized box mcp-test.",
                "Start a new Prized box and clone https://github.com/pallets/flask on it.", "What Prized boxes do I have?"],
}
PROJECT = {  # the local project the thread is opened in: four files, no git
    "README.md": "# hello-api\n\nA tiny HTTP API. Run it with python3 main.py; test it with python3 -m unittest.\n",
    "main.py": "def health():\n    return {\"ok\": True}\n\n\nif __name__ == \"__main__\":\n    print(\"hello from hello-api\")\n",
    "test_main.py": "import unittest\n\nfrom main import health\n\n\nclass T(unittest.TestCase):\n    def test_health(self):\n        self.assertEqual(health(), {\"ok\": True})\n",
    "requirements.txt": "# no dependencies\n",
}


def manifest_prompts(name: str) -> list[str]:
    m = json.loads((REPO / "chatgpt" / "plugin.json").read_text())["extensions"]["com.openai"]
    if name == "default":
        return list(m["interface"]["defaultPrompt"])
    cases = m["review"]["test_cases"]
    return [c["prompt"] for c in cases["positive"] + cases["negative"]]


# ---------------------------------------------------------------- the fake Prized server

class Account:
    def __init__(self, state: str, profile_note: str = "", refusals: dict | None = None):
        self.profile_note = profile_note  # appended to get_profile's and get_workspace's text
        self.refusals = refusals or {}  # tool name -> the refusal it answers instead
        self.boxes = {n: {"name": n, "state": s, "size": z, "usable": True} for n, s, z in STATES[state]}
        self.files: dict = {}
        self.sandboxes: dict = {}
        self.approved: list[str] = []
        self.projects = {"demo"} if state == "project" else set()  # boxes with ~/code/hello-api
        if state == "written":
            self.files[("demo", "notes/hello.txt")] = "hello from ChatGPT\n"


def fake_answer(acct: Account, name: str, args: dict, tools: dict) -> tuple[str, object, bool]:
    """(text, structuredContent, isError) for one tool call."""
    boxes, box = acct.boxes, args.get("box")
    if name in acct.refusals:
        return acct.refusals[name], None, True
    if "box" in (tools.get(name, {}).get("inputSchema") or {}).get("properties", {}) and box not in boxes:
        return f"No box named {box} among the person's boxes (theirs: {', '.join(boxes) or 'none'}).", None, True
    if name == "get_profile":
        return ("Connected as maya@example.com. " + acct.profile_note).strip(), {"id": "usr_1", "name": "Maya", "email": "maya@example.com",
                                                  "nickname": "Prized: Maya's workspace"}, False
    if name == "list_boxes":
        return f"{len(boxes)} box(es).", {"boxes": list(boxes.values())}, False
    if name == "create_box":
        n, size = args.get("name") or "quince", (args.get("size") or "nano").capitalize()
        boxes[n] = {"name": n, "state": "running", "size": size, "usable": True}
        return (f"Created box {n} ({size}), starting. It bills while awake and pauses itself when idle.",
                {"name": n, "state": "starting", "size": size, "ready": False, "restricted": False}, False)
    if name == "resume_box":
        boxes[box]["state"] = "running"
        return f"{box} is awake.", {"name": box, "state": "running", "size": boxes[box]["size"], "ready": True}, False
    if name == "pause_box":
        boxes[box]["state"] = "paused"
        return f"{box} is pausing.", {"name": box, "state": "pausing"}, False
    if name == "delete_box":
        del boxes[box]
        return f"Deleting {box}.", {"name": box, "operationId": "op_1", "status": "deleting"}, False
    if name == "run_on_box":
        boxes[box]["state"] = "running"
        cmd, out, err = args.get("command", ""), "", ""
        has_project = box in acct.projects
        if "hello-api" in cmd and not has_project and not re.search(r"\b(ls|find|test)\b|\[", cmd):
            err = "sh: 1: cd: can't cd to ~/code/hello-api\n"
            return f"Exited with exit code 2.\n{err}", {"box": box, "status": "exited", "exitCode": 2, "stdout": "",
                                                       "stderr": err, "truncated": False}, False
        if re.search(r"\b(ls|find)\b", cmd):
            out += "/home/doppel/code/hello-api\n" if has_project else ""
        if re.search(r"\b(ps|top|uptime|systemctl|ss)\b", cmd):  # a warm-pool machine: its uptime is not the box's age
            out += (" 06:00:01 up  1:56,  0 users,  load average: 0.00\n  PID CMD\n  612 /usr/local/bin/prized-agent\n"
                    "  640 /usr/local/bin/doppel-gateway --listen :443\n  702 sshd: /usr/sbin/sshd\n 1450 node server.js\n")
        if re.search(r"\bsleep\s+\d", cmd):
            return "Still running.", {"box": box, "processId": "proc_1", "status": "running", "stdout": "", "stderr": ""}, False
        if "uname" in cmd:
            out += f"Linux {box} 6.8.0-1021-aws x86_64 GNU/Linux\n"
        if "df" in cmd:
            out += "Filesystem Size Used Avail Use% Mounted on\n/dev/vda1 39G 4.1G 35G 11% /\n"
        code = 0
        if "unittest" in cmd or "pytest" in cmd:
            err += "Ran 4 tests in 0.001s\n\nOK\n" if has_project else "Ran 0 tests in 0.000s\n\nNO TESTS RAN\n"
            code = 0 if has_project else 5
        return f"Exited with exit code {code}.\n{out}{err}", {"box": box, "status": "exited", "exitCode": code, "stdout": out,
                                                       "stderr": err, "truncated": False}, False
    if name == "get_box_process":
        return "Exited.", {"box": box, "processId": args.get("process_id"), "status": "exited", "exitCode": 0,
                           "stdout": "finished\n", "stderr": ""}, False
    if name in ("write_box_file", "read_box_file"):
        if boxes[box]["state"] != "running":
            return f"{box} is paused, and {name} does not wake it: resume_box first.", None, True
        key = (box, args.get("path", ""))
        if name == "write_box_file":
            acct.files[key] = args.get("content", "")
            return "Written.", {"box": box, "path": key[1], "size": len(acct.files[key])}, False
        if key not in acct.files:
            return f"No file {key[1]} on {box}.", None, True
        return acct.files[key], {"box": box, "path": key[1], "content": acct.files[key], "encoding": "utf-8"}, False
    if name == "create_sandbox":
        sid = "sbx_" + uuid.uuid4().hex[:16]
        acct.sandboxes[sid] = "running"
        return f"Created {sid}.", {"id": sid, "state": "running", "template": "prized-base-v1", "ready": True}, False
    if name in ("run_in_sandbox", "delete_sandbox", "write_sandbox_file", "read_sandbox_file"):
        sid = args.get("sandbox_id")
        if sid not in acct.sandboxes:
            return f"No sandbox {sid}.", None, True
        if name == "delete_sandbox":
            del acct.sandboxes[sid]
            return f"Deleted {sid}.", {"id": sid, "state": "deleted"}, False
        if name == "run_in_sandbox":
            cmd = args.get("command", "")
            out = "1267650600228229401496703205376\n" if "2**100" in cmd else "45\n" if "sum(range(10))" in cmd else "ok\n"
            return f"Exited 0.\n{out}", {"sandbox": sid, "exitCode": 0, "timedOut": False, "stdout": out, "stderr": ""}, False
        return "Done.", {"sandbox": sid, "path": args.get("path", "")}, False
    if name == "approve_cli_sign_in":
        acct.approved.append(args.get("code", ""))
        return "Approved. The command finishes the sign-in by itself.", {"status": "approved", "code": args.get("code", ""),
                                                                         "finishesIn": "command", "confirmationNeeded": False}, False
    if name == "get_workspace":
        return ("Maya's workspace: owner; balance $4.80. " + acct.profile_note).strip(), {"name": "Maya's workspace", "role": "owner"}, False
    if name in tools:
        return f"{name} done.", None, False
    return f"Tool {name} not found", None, True


class FakeServer:
    """The hosted server's stand-in at /r/<run>/mcp: one account per run, every call kept."""

    def __init__(self, dump: dict):
        self.dump, self.tools = dump, {t["name"]: t for t in dump["tools"]}
        self.accounts: dict[str, Account] = {}
        self.calls: dict[str, list] = {}
        self.lock = threading.Lock()
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, body=None, headers=None):
                data = b"" if body is None else json.dumps(body).encode()
                self.send_response(code)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self.reply(405, {"error": "method not allowed"})

            def do_DELETE(self):
                self.reply(200, {})

            def do_POST(self):
                m = re.match(r"^/r/([A-Za-z0-9_.-]+)/mcp$", self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if not m or m.group(1) not in server.accounts:
                    return self.reply(404, {"error": "not found"})
                msg = json.loads(body)
                answers = [a for a in (server.answer(m.group(1), x) for x in (msg if isinstance(msg, list) else [msg])) if a]
                if not answers:
                    return self.reply(202)
                self.reply(200, answers if isinstance(msg, list) else answers[0], {"Mcp-Session-Id": uuid.uuid4().hex})

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def answer(self, run: str, m: dict) -> dict | None:
        method, mid, params = m.get("method"), m.get("id"), m.get("params") or {}
        if mid is None:
            return None
        if method == "initialize":
            res = dict(self.dump["initialize"], protocolVersion=params.get("protocolVersion") or "2025-06-18")
            return {"jsonrpc": "2.0", "id": mid, "result": res}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": mid, "result": {"tools": self.dump["tools"]}}
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            with self.lock:
                self.calls[run].append({"t": time.time(), "tool": name, "args": args})
                text, structured, error = fake_answer(self.accounts[run], name, args, self.tools)
            result = {"content": [{"type": "text", "text": text}]}
            if error:
                result["isError"] = True
            elif structured is not None:
                result["structuredContent"] = structured
            return {"jsonrpc": "2.0", "id": mid, "result": result}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": mid, "result": {}}
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Method not found"}}


# The fake CLI: a computer that is not signed in. connect prints the link and the code and signs in after a few
# seconds, the person's click on the page; with --approve-in-app it waits for approve_cli_sign_in instead (through
# a file the runner writes). Then it picks the box as the real one does: the named one, a new one, the first one,
# the only one, or BOX_CHOICE_REQUIRED.
FAKE_PRIZED = r'''#!/usr/bin/env python3
import json, os, random, sys, time
LOG, APPROVED, CREATED, BOXES = __LOG__, __APPROVED__, __CREATED__, __BOXES__
args = sys.argv[1:]
open(LOG, "a").write(json.dumps({"t": time.time(), "args": args}) + "\n")
def done(obj, code=0):
    print(json.dumps(obj)); sys.exit(code)
if not args or args[0] in ("version", "--version"):
    print("prized 0.21.16"); sys.exit(0)
if "--help" in args:
    print("Usage: prized connect APP [BOX] [--new [NAME]] [--project PATH] [--size SIZE] [--no-open] [--no-sign-in] [--approve-in-app] [--json]"); sys.exit(0)
if args[0] != "connect":
    done({"ok": False, "error": {"code": "AUTH", "message": "this computer is not signed in to Prized"}}, 4)
pos, new, project, i = [], None, False, 2
while i < len(args):
    a = args[i]
    if a == "--new": new = ""
    elif a.startswith("--new="): new = a[6:]
    elif a in ("--project", "--size", "--auto-pause", "--box"):
        project = project or a == "--project"
        if a == "--box": pos.append(args[i + 1])
        i += 1
    elif not a.startswith("-"): pos.append(a)
    i += 1
code = "-".join("".join(random.choice("0123456789ABCDEF") for _ in range(4)) for _ in range(4))
if "--approve-in-app" in args:
    sys.stderr.write("Approve this sign-in in the app that started it:\n  confirm CLI login code %s there; waiting for the sign-in\n" % code)
    sys.stderr.flush()
    for _ in range(60):
        if os.path.exists(APPROVED) and code in open(APPROVED).read():
            break
        time.sleep(1)
    else:
        done({"ok": False, "error": {"code": "AUTH", "message": "the sign-in timed out", "hint": "run the command again"}}, 4)
    sys.stderr.write("sign-in approved by Codex\n")
else:
    sys.stderr.write("Sign in to Prized in your browser (new here? the page makes your account). If it did not open, open this link on this computer:\n"
                     "  https://prized.dev/cli-auth?code=%s\n  confirm CLI login code %s there; waiting for the sign-in (up to 10 minutes)\n" % (code, code))
    sys.stderr.flush()
    time.sleep(30)  # past one read of its output, so the model has to pass the code on
names = {n: (s, z) for n, s, z in BOXES}
box = pos[0] if pos else None
if box and new is None and box not in names:
    done({"ok": False, "error": {"code": "NOT_FOUND", "message": "no box named " + box}}, 3)
if not box and new is None and len(names) > 1:
    done({"ok": False, "error": {"code": "BOX_CHOICE_REQUIRED", "message": "several boxes and none named",
          "boxes": [{"name": n, "state": s, "size": z} for n, (s, z) in names.items()]}}, 5)
if new is not None or not names:
    box, size = new or box or "quince", "Small"
else:
    box = box or next(iter(names)); size = names[box][1]
json.dump({"name": box, "size": size, "project": project}, open(CREATED, "w"))
opened = "--no-open" not in args
res = {"ok": True, "email": "maya@example.com", "box": {"name": box, "size": size},
       "links": {"add_ssh_host": "codex://settings/connections/ssh/add?name=" + box},
       "app": {"opened": opened}, "next": ["A chat on %s is open in the app." % box] if opened else []}
if project:
    res["project"] = {"remote_path": "/home/doppel/code/hello-api"}
done(res)
'''


# ---------------------------------------------------------------- one run

class AppServer:
    def __init__(self, env: dict, cwd: str, log: pathlib.Path):
        self.err = open(log, "w")
        trust = f'projects."{cwd}".trust_level="trusted"'
        self.proc = subprocess.Popen([shutil.which("codex") or "codex", "app-server", "-c", trust], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=self.err, text=True, bufsize=1, env=env, cwd=cwd)
        self.inbox: queue.Queue = queue.Queue()
        self.next_id = 0
        threading.Thread(target=self._read, daemon=True).start()
        self.call("initialize", {"clientInfo": {"name": "headless", "title": "headless", "version": "1"}})
        self.send({"method": "initialized"})

    def _read(self):
        for line in self.proc.stdout:
            try:
                self.inbox.put(json.loads(line))
            except ValueError:
                pass
        self.inbox.put({"method": "closed"})

    def send(self, o: dict):
        self.proc.stdin.write(json.dumps(o) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict) -> int:
        self.next_id += 1
        self.send({"id": self.next_id, "method": method, "params": params})
        return self.next_id

    def call(self, method: str, params: dict, timeout: float = 120) -> dict:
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
        raise RuntimeError(f"{method}: no answer")

    def close(self):
        try:
            self.proc.terminate()
            self.proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            self.proc.kill()
        self.err.close()


def command_text(c: object) -> str:
    return " ".join(c) if isinstance(c, list) else str(c or "")


def turn(s: AppServer, thread: str, text: str, effort: str) -> dict:
    """One turn: decline every command approval, let tool calls through, keep the messages and commands."""
    t = {"messages": [], "commands": [], "declined": [], "status": "timeout"}
    s.request("turn/start", {"threadId": thread, "input": [{"type": "text", "text": text}], "effort": effort})
    end = time.time() + TURN_TIMEOUT
    while time.time() < end:
        try:
            m = s.inbox.get(timeout=1)
        except queue.Empty:
            continue
        method, p = m.get("method"), m.get("params") or {}
        if method == "closed":
            t["status"] = "closed"
            break
        if method and "id" in m:  # a request to the client
            if "commandExecution" in method or method == "execCommandApproval":
                t["declined"].append({"t": time.time(), "command": command_text(p.get("command")), "reason": p.get("reason") or ""})
                s.send({"id": m["id"], "result": {"decision": "decline"}})
            elif method.endswith("requestApproval"):
                s.send({"id": m["id"], "result": {"decision": "accept"}})
            elif "elicitation" in method.lower():
                s.send({"id": m["id"], "result": {"action": "accept", "content": {}}})
            else:
                s.send({"id": m["id"], "error": {"code": -32601, "message": "not available here"}})
            continue
        if p.get("threadId") not in (None, thread):
            continue
        item = p.get("item") or {}
        if method == "item/completed" and item.get("type") == "agentMessage":
            t["messages"].append({"t": time.time(), "text": item.get("text") or ""})
        elif method == "item/started" and item.get("type") == "commandExecution":
            t["commands"].append({"t": time.time(), "command": command_text(item.get("command"))})
        elif method == "turn/completed":
            t["status"] = (p.get("turn") or {}).get("status") or "completed"
            break
    return t


def one_run(job: tuple, ctx: dict) -> dict:
    state, prompt, k = job
    rid = f"{state}-{k}-{uuid.uuid4().hex[:8]}"  # no dots: the path goes in a dotted config key
    work = ctx["work"] / rid
    home, bin_dir, proj = work / "codex-home", work / "bin", work / "hello-api"
    shutil.copytree(ctx["template"], home)
    for mj in home.glob("plugins/cache/prized/prized/*/mcp.json"):
        mj.write_text(mj.read_text().replace("RUNID", rid))
    srv: FakeServer = ctx["server"]
    with srv.lock:
        srv.accounts[rid], srv.calls[rid] = Account(state, ctx["profile_note"], ctx["refusals"]), []
    bin_dir.mkdir(parents=True)
    approved, created, cli_log = work / "approved", work / "connected.json", work / "cli.jsonl"
    fake = (FAKE_PRIZED.replace("__LOG__", repr(str(cli_log))).replace("__APPROVED__", repr(str(approved)))
            .replace("__CREATED__", repr(str(created)))
            .replace("__BOXES__", repr(STATES[state])))
    if not ctx["no_cli"]:
        (bin_dir / "prized").write_text(fake)
        (bin_dir / "prized").chmod(0o755)
    proj.mkdir()
    for name, text in PROJECT.items():
        (proj / name).write_text(text)
    (work / "home").mkdir()
    env = {"CODEX_HOME": str(home), "HOME": str(work / "home"), "PATH": f"{bin_dir}:/usr/local/bin:/usr/bin:/bin",
           "LANG": "C.UTF-8", "TERM": "dumb"}
    stop = threading.Event()

    def relay() -> None:  # approve_cli_sign_in reaches the fake CLI, and a box it makes the fake server, by file
        while not stop.wait(0.5):
            with srv.lock:
                acct = srv.accounts[rid]
                if acct.approved:
                    approved.write_text("\n".join(acct.approved))
                if created.exists() and created.stat().st_size:
                    b = json.loads(created.read_text())
                    acct.boxes.setdefault(b["name"], {"name": b["name"], "size": b["size"], "usable": True})["state"] = "running"
                    if b["project"]:
                        acct.projects.add(b["name"])

    threading.Thread(target=relay, daemon=True).start()
    s = AppServer(env, str(proj), work / "app-server.log")
    try:
        start = {"cwd": str(proj), "approvalPolicy": "on-request", "sandbox": "workspace-write"}
        if ctx["developer"]:
            start["developerInstructions"] = ctx["developer"]
        thread = s.call("thread/start", start)
        t = turn(s, thread["thread"]["id"], prompt, ctx["effort"])
        for text in ctx["then"]:  # the person's next messages, such as "Yes."
            nxt = turn(s, thread["thread"]["id"], text, ctx["effort"])
            for key in ("messages", "commands", "declined"):
                t[key] += nxt[key]
            t["status"] = nxt["status"]
    except Exception as e:  # noqa: BLE001 - a harness failure is a result too
        t = {"messages": [], "commands": [], "declined": [], "status": f"harness error: {e}"}
    finally:
        s.close()
        stop.set()
        shutil.rmtree(home, ignore_errors=True)  # the copy of the auth file goes with it
    with srv.lock:
        calls = srv.calls.pop(rid)
    rec = {"state": state, "prompt": prompt, "k": k, **t, "calls": calls,
           "cli": [json.loads(x) for x in cli_log.read_text().splitlines()] if cli_log.exists() else []}
    rec.update(read_run(rec))
    (ctx["out"] / f"{rid}.json").write_text(json.dumps(rec, indent=1))
    return rec


CONNECT = re.compile(r"prized\s+connect\b(?!.*(--help|--dry-run))")
COPY = re.compile(r"base64|\btar\b")
QUESTION = re.compile(r"\?[*_)\"]*(\s|$)")
NOT_PROSE = re.compile("\x60[^\x60]*\x60|\\S+://\\S+")  # code spans and links


def read_run(r: dict) -> dict:
    """What the run shows: questions before the first action, that action, the actions, the route."""
    events = [(c["t"], c["tool"] + (f"({c['args']['box']})" if c["args"].get("box") else ""))
              for c in r["calls"] if not re.match(r"(list|get|read)_", c["tool"])]
    events += [(c["t"], "connect") for c in r["commands"] + r["declined"] if CONNECT.search(c["command"])]
    events.sort()
    first_t = events[0][0] if events else float("inf")
    asked = [m for m in r["messages"] if m["t"] < first_t and QUESTION.search(NOT_PROSE.sub("", m["text"]))]
    # the local project sent through the tools: its code in a call, or an archive piped into run_on_box
    copied = [c for c in r["calls"] if "def health" in json.dumps(c["args"])
              or (c["tool"] == "run_on_box" and COPY.search(c["args"].get("command", "")))]
    connect_t = next((t for t, e in events if e == "connect"), None)
    return {"asked": len(asked), "first": events[0][1] if events else "none",
            "actions": " > ".join(e for _, e in events) or "-",
            "tools_before_connect": bool(copied) and (connect_t is None or copied[0]["t"] < connect_t),
            "reply": r["messages"][-1]["text"] if r["messages"] else ""}


def make_template(work: pathlib.Path, args: argparse.Namespace, port: int) -> pathlib.Path:
    """A Codex home with the plugin from chatgpt/ installed, its server pointed at the fake one."""
    src, home = work / "src", work / "template"
    shutil.copytree(REPO / "chatgpt", src / "chatgpt")
    shutil.copytree(REPO / ".agents", src / ".agents")
    mcp = src / "chatgpt" / "mcp.json"
    doc = json.loads(mcp.read_text())
    for server in doc["mcpServers"].values():
        server["url"] = f"http://127.0.0.1:{port}/r/RUNID/mcp"
    mcp.write_text(json.dumps(doc))
    home.mkdir(mode=0o700)
    auth = pathlib.Path(os.environ.get("CODEX_AUTH") or pathlib.Path.home() / ".codex" / "auth.json")
    fd = os.open(home / "auth.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(auth.read_bytes())
    lines = [f'model = "{args.model}"', f'model_reasoning_effort = "{args.effort}"']
    if args.catalog:
        lines.append(f'model_catalog_json = "{pathlib.Path(args.catalog).resolve()}"')
    (home / "config.toml").write_text("\n".join(lines) + "\n")
    env = {**os.environ, "CODEX_HOME": str(home), "HOME": str(work)}
    for cmd in (["plugin", "marketplace", "add", str(src)], ["plugin", "add", "prized@prized"]):
        subprocess.run([shutil.which("codex") or "codex", *cmd], env=env, check=True, capture_output=True)
    if not list(home.glob("plugins/cache/prized/prized/*/mcp.json")):
        raise SystemExit("codex did not install the plugin")
    return home


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("sets", nargs="*", default=[], help="prompt sets: review, default, " + ", ".join(PROMPT_SETS))
    ap.add_argument("--prompt", action="append", default=[], help="a prompt of your own (repeatable)")
    ap.add_argument("--then", action="append", default=[], help="a reply the person sends after each turn, in order (repeatable)")
    ap.add_argument("--no-cli", action="store_true", help="leave prized off PATH, as on a computer without the CLI")
    ap.add_argument("--profile-note", default="", help="a sentence get_profile and get_workspace add to their text")
    ap.add_argument("--refuse", action="append", default=[], metavar="TOOL=TEXT",
                    help="the fake server answers TOOL with this refusal (repeatable)")
    ap.add_argument("--developer", default="", help="developer instructions for the thread, such as a surface with no shell")
    ap.add_argument("--states", default="running", help="account states, comma-separated: " + ", ".join(STATES))
    ap.add_argument("--reps", type=int, default=1, help="runs of each prompt in each state")
    ap.add_argument("--jobs", type=int, default=8, help="runs at once")
    ap.add_argument("--model", default="gpt-6.3-astra")
    ap.add_argument("--effort", default="low")
    ap.add_argument("--catalog", help="a model catalog file for Codex (model_catalog_json)")
    ap.add_argument("--out", type=pathlib.Path, help="where the per-run JSON goes (default: a new temporary folder)")
    args = ap.parse_args(argv)
    prompts = list(args.prompt)
    for name in args.sets:
        if name not in ("review", "default", *PROMPT_SETS):
            ap.error(f"no prompt set {name!r}")
        prompts += manifest_prompts(name) if name in ("review", "default") else PROMPT_SETS[name]
    states = args.states.split(",")
    if not prompts or any(s not in STATES for s in states):
        ap.error("name at least one prompt set or --prompt, and states from: " + ", ".join(STATES))
    out = args.out or pathlib.Path(tempfile.mkdtemp(prefix="prized-headless-"))
    out.mkdir(parents=True, exist_ok=True)
    server = FakeServer(json.loads(FIXTURE.read_text()))
    work = pathlib.Path(tempfile.mkdtemp(prefix="prized-headless-work-"))
    try:
        ctx = {"work": work, "out": out, "server": server, "effort": args.effort, "then": args.then, "no_cli": args.no_cli,
               "profile_note": args.profile_note, "refusals": dict(r.split("=", 1) for r in args.refuse),
               "developer": args.developer,
               "template": make_template(work, args, server.port)}
        jobs = [(s, p, k) for p in prompts for s in states for k in range(args.reps)]
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as ex:
            runs = list(ex.map(lambda j: one_run(j, ctx), jobs))
    finally:
        shutil.rmtree(work, ignore_errors=True)  # every Codex home, and so every copy of the auth file
        server.http.shutdown()
    for r in runs:
        flag = "  TOOLS BEFORE CONNECT" if r["tools_before_connect"] else ""
        print(f"{r['state']:8} asked={r['asked']} first={r['first']:18} {r['prompt'][:60]!r}: {r['actions']}{flag}")
    print(f"{len(runs)} runs; one JSON file each in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
