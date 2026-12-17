---
name: prized-sandboxes
description: Run code, scripts, tests and untrusted or AI-generated code in Prized Sandboxes, throwaway cloud Linux machines that start in seconds and are deleted when the job is done, through the Prized tools. Use when the person asks to run something in a sandbox or a clean machine, run code somewhere other than their own computer, run copies in parallel, or check on, pause, resume or delete their Prized sandboxes.
---

# Prized Sandboxes

A sandbox is a Linux microVM (Ubuntu 24.04, user `prized`, no sudo, outbound internet) that starts in seconds. It bills per second while running and only for storage while paused. These tools work in ChatGPT on the web, the phone and the desktop app, and in Codex.

## Rules

The person's explicit instructions come before these defaults. These hold either way:

- Ask first, and wait for a yes, before anything that spends money: `create_sandbox`, `fork_sandbox` (say how many copies), `resume_sandbox`, and `run_in_sandbox` on a sandbox whose `state` is `paused` (it resumes it). For example: "May I start a sandbox? It is deleted when the job is done." Asking for a sandbox is not that yes, and neither is a prompt to approve the tool call.
- Never create or fork again because an answer was not ready or unclear: check `list_sandboxes` first. The tools say so too.
- Delete every sandbox you started when the job is done, even when it failed (`delete_sandbox`), unless the person wants to keep it.
- Never ask for a password, a sign-in code or an API key in the chat, and never pass the person's secrets into a sandbox.
- Never quote prices from memory: link https://prized.dev/pricing. Relay a refusal for money or a limit as the tool words it; never start a checkout or pick a plan.

## Steps

1. Ask (above), and stop until the person answers.
2. `create_sandbox`. Leave `template` at `prized-base-v1` (Python 3, Node.js 22, git, build tools) unless the job needs `prized-agent-v1`; set `vcpu`, `memory_gb` or `disk_gb` only when asked. It answers `id` (`sbx_...`), `state` and `ready`. If `ready` is false, check `list_sandboxes` until its `state` is `running`.
3. `run_in_sandbox` with `sandbox_id` and `command` (run with `bash -c` in `/home/prized/work`; `cwd` and `env` are optional). It runs for at most `timeout_seconds` (default 30, at most 40) and always comes back finished: read `exitCode`, `stdout` and `stderr`. `timedOut` true (`exitCode` -1) means it was killed at the limit. For longer work, start it in the background, `nohup <command> > log.txt 2>&1 &`, then read `log.txt` with later `run_in_sandbox` calls (`tail log.txt`) until it is done.
4. Files: `write_sandbox_file` (`sandbox_id`, `path`, `content`) puts a script or data in; `read_sandbox_file` (`sandbox_id`, `path`; long text continues from `nextOffset` with `offset`) reads a result. Paths are relative to `/home/prized/work`, or absolute under `/home/prized`. Both need a running sandbox: for a paused one, `resume_sandbox` first, after a yes.
5. The same setup in parallel: `fork_sandbox` with `sandbox_id` and `count` (1 to 5) copies it, files and running processes included; its answer lists the copies in `sandboxes`. Run the job in each.
6. `delete_sandbox` (`sandbox_id`) for each one you started, then report the results.

`pause_sandbox` keeps a sandbox for later when the person asks; it bills only for storage while paused. A sandbox also pauses itself after 15 idle minutes by default, background jobs included. `list_sandboxes` shows only the sandboxes made through this connection.

A sandbox is for a job with an end. For work that should run for hours, needs sudo, or should be there tomorrow, use a box (the prized-boxes skill).
