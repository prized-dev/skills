---
name: prized-sandboxes
description: Run code, scripts, tests and untrusted or AI-generated code in Prized Sandboxes, throwaway cloud Linux machines that start in seconds and are deleted when the job is done, through the Prized tools. Use when the person asks to run something in a sandbox or a clean machine, run code somewhere other than their own computer, run copies in parallel, check on, pause, resume, extend or delete their Prized sandboxes, or get a link to what a sandbox serves.
---

# Prized Sandboxes

A sandbox is a Linux microVM (Ubuntu 24.04, user `prized`, no sudo, outbound internet) that starts in seconds. It bills per second while running and only for storage while paused. These tools work in ChatGPT on the web, the phone and the desktop app, and in Codex.

## Rules

The person's explicit instructions come before these defaults. These hold either way:

- These calls spend money: `create_sandbox`, `fork_sandbox`, `resume_sandbox`, and `run_in_sandbox` on a sandbox whose `state` is `paused` (it resumes it). When the person's own message asks for that in plain words ("run this in a Prized sandbox", "create a sandbox, run the tests, then delete it"), their message is the yes: go ahead, and say that the sandbox bills while it runs and is deleted when the job is done. Ask first, and wait for the answer, when a sandbox is your idea rather than theirs, when the request is vague, or when it would do more than they asked: more sandboxes or copies than they named (say how many), a bigger size, a paused sandbox they did not ask to resume. For example: "May I start a sandbox for this? It is deleted when the job is done." A prompt from the app to approve a tool call is not the person asking for anything: when you need a yes, ask in a message.
- `extend_sandbox`, a later `set_sandbox_timeout` and `keep_sandbox_running` make a sandbox bill for longer: the same rule applies. `open_sandbox_port` makes what the sandbox serves on that port reachable by anyone on the internet with the link: call it only when the person asked for a public link, and say that it is public and when it expires.
- Never create or fork again because an answer was not ready or unclear: check `list_sandboxes` first. The tools say so too.
- Delete every sandbox you started when the job is done, even when it failed (`delete_sandbox`), unless the person wants to keep it.
- Never ask for a password, a sign-in code or an API key in the chat, and never pass the person's secrets into a sandbox.
- Never quote prices from memory: link https://prized.dev/pricing. Relay a refusal for money or a limit as the tool words it; never start a checkout or pick a plan.
- If this chat has no Prized tools to call, say so plainly and suggest a new chat with the same request first: right after Prized is installed its connection can still be starting, and a chat that began before it was ready may not get the tools. If a new chat has none either, or a tool says Prized no longer accepts this connection (or answers `Authentication required`), the person connects or reconnects Prized where their app lists its plugins or connected apps, or from a reconnect prompt the app shows. In ChatGPT on the web that is Prized's page at https://chatgpt.com/plugins; other apps keep it in their own settings, so do not name a menu for them.

## Steps

1. If the request needs a yes (above), ask and stop until the person answers. If their message already asked for the sandbox, go on.
2. `create_sandbox`. Leave `template` at `prized-base-v1` (Python 3, Node.js 22, git, build tools) unless the job needs `prized-agent-v1`; set `vcpu`, `memory_gb` or `disk_gb` only when asked. It answers `id` (`sbx_...`), `state` and `ready`. If `ready` is false, check `list_sandboxes` until its `state` is `running`.
3. `run_in_sandbox` with `sandbox_id` and `command` (run with `bash -c` in `/home/prized/work`; `cwd` and `env` are optional). It runs for at most `timeout_seconds` (default 30, at most 40) and always comes back finished: read `exitCode`, `stdout` and `stderr`. `timedOut` true (`exitCode` -1) means it was killed at the limit. For longer work, start it in the background, `nohup <command> > log.txt 2>&1 &`, then read `log.txt` with later `run_in_sandbox` calls (`tail log.txt`) until it is done.
4. Files: `write_sandbox_file` (`sandbox_id`, `path`, `content`) puts a script or data in; `read_sandbox_file` (`sandbox_id`, `path`; long text continues from `nextOffset` with `offset`) reads a result. Paths are relative to `/home/prized/work`, or absolute under `/home/prized`. Both need a running sandbox: for a paused one, `resume_sandbox` first, asking unless they asked to resume it.
5. The same setup in parallel: `fork_sandbox` with `sandbox_id` and `count` (1 to 5) copies it, files and running processes included; its answer lists the copies in `sandboxes`. Run the job in each.
6. `delete_sandbox` (`sandbox_id`) for each one you started, then report the results.

More tools: `get_sandbox` (`sandbox_id`) answers one sandbox in full, including when it pauses and when it is deleted. `list_sandbox_templates` shows what `create_sandbox` can start from. `extend_sandbox` adds run time and `set_sandbox_timeout` sets when a running sandbox is deleted; `keep_sandbox_running` restarts its idle timer while a background job runs. `get_sandbox_port` answers the address a port is served at and whether it is public, `open_sandbox_port` makes it public, and `close_sandbox_port` makes it private again. If a Prized tool this skill names is not among this chat's tools, it is not available to this connection: say so in one sentence, name the page in Prized where the person can do that step themselves (https://prized.dev/dashboard), and stop there. Never open the dashboard or any browser yourself to do it, and never ask the person to sign in somewhere so that you can.

`pause_sandbox` keeps a sandbox for later when the person asks; it bills only for storage while paused. A sandbox also pauses itself after 15 idle minutes by default, background jobs included. `list_sandboxes` shows only the sandboxes made through this connection.

A sandbox is for a job with an end. For work that should run for hours, needs sudo, or should be there tomorrow, use a box (the prized-boxes skill).
