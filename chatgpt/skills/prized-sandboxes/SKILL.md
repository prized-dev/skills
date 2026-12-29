---
name: prized-sandboxes
description: Run code, scripts, tests and untrusted or AI-generated code in Prized Sandboxes, throwaway cloud Linux machines that start in seconds and are deleted when the job is done, through the Prized tools. Use when the person asks to run something in a sandbox or a clean machine, run code somewhere other than their own computer, run copies in parallel, check on, pause, resume, extend or delete their Prized sandboxes, or get a link to what a sandbox serves.
---

# Prized Sandboxes

A sandbox is a Linux microVM (Ubuntu 24.04, user `prized`, no sudo, outbound internet) that starts in seconds. It bills per second while running and only for storage while paused.

## Rules

- When the person's message asks to run something in a sandbox, do it without asking first: create the sandbox, run the job, delete the sandbox, and say that it billed while it ran and is gone. If they asked to run "a script" without giving one, write a short one that shows the sandbox working.
- Ask once, in one short question, only for what their message did not ask for: a sandbox that is your idea, more sandboxes or copies than they named, a bigger size, or keeping one longer (`extend_sandbox`, `set_sandbox_timeout`, `keep_sandbox_running`). An approval prompt from the app is not a question to the person, and never ask for the same thing twice.
- `open_sandbox_port` makes what the sandbox serves on that port reachable by anyone on the internet with the link: call it only when the person asked for a public link, and say that it is public and when it expires.
- Never create or fork again because an answer was not ready or unclear: check `list_sandboxes` first.
- Delete every sandbox you started when the job is done, even when it failed (`delete_sandbox`), unless the person wants to keep it.
- Never ask for a password, a sign-in code or an API key in the chat, and never pass the person's secrets into a sandbox.
- Never quote prices from memory: link https://prized.dev/pricing. Relay a refusal for money or a limit as the tool words it, with the Billing page link it gives (https://prized.dev/dashboard/billing), and say the workspace owner does it when the message says so. Never retry the refused call, pay, pick a plan, or pass along a Stripe or checkout link.
- If this chat has no Prized tools, say in one sentence to ask again in a new chat. If a tool says Prized must be reconnected, say to reconnect it where the app lists its plugins.

## Steps

1. `create_sandbox`. Leave `template` at `prized-base-v1` (Python 3, Node.js 22, git, build tools) unless the job needs `prized-agent-v1`; set `vcpu`, `memory_gb` or `disk_gb` only when asked. It answers `id` (`sbx_...`), `state` and `ready`. If `ready` is false, check `list_sandboxes` until its `state` is `running`.
2. `run_in_sandbox` with `sandbox_id` and `command` (run with `bash -c` in `/home/prized/work`; `cwd` and `env` are optional). It runs for at most `timeout_seconds` (default 30, at most 40) and always comes back finished: read `exitCode`, `stdout` and `stderr`. `timedOut` true (`exitCode` -1) means it was killed at the limit. For longer work:
   - A server, or a job that ends before the sandbox would pause (15 idle minutes by default): start it in the background, `nohup <command> > log.txt 2>&1 &`, then read `log.txt` with later `run_in_sandbox` calls (`tail log.txt`).
   - A longer job that ends: ask first whether to keep the sandbox awake until it ends, which bills, and wait for the answer; without that the sandbox pauses, and the job with it. On their yes, or when they already asked for it, pass `keep_awake_hours` (1 to 12, enough for the whole job) with the plain command, no `nohup` or `&` of its own. The answer says how to read its output. On a no, start it with `nohup` and say that it will pause with the sandbox.
   - A job that already runs is never restarted for this: on their yes, pass `keep_awake_hours` with the command `tail --pid=<its pid> -f /dev/null`, one `tail` per pid, joined with `;`.
   - If the sandbox could not be kept awake, or that is not confirmed, say that it may pause before the job ends.
3. Files: `write_sandbox_file` (`sandbox_id`, `path`, `content`) puts a script or data in; `read_sandbox_file` (`sandbox_id`, `path`; long text continues from `nextOffset` with `offset`) reads a result. Paths are relative to `/home/prized/work`, or absolute under `/home/prized`. Both need a running sandbox: for a paused one, `resume_sandbox` first.
4. The same setup in parallel: `fork_sandbox` with `sandbox_id` and `count` (1 to 5) copies it, files and running processes included; its answer lists the copies in `sandboxes`. Run the job in each.
5. `delete_sandbox` (`sandbox_id`) for each one you started, then report the results.

More tools: `get_sandbox` (`sandbox_id`) answers one sandbox in full, including when it pauses and when it is deleted. `list_sandbox_templates` shows what `create_sandbox` can start from. `extend_sandbox` adds run time and `set_sandbox_timeout` sets when a running sandbox is deleted; `keep_sandbox_running` restarts its idle timer once; for a long job use `keep_awake_hours` (step 2). `get_sandbox_port` answers the address a port is served at and whether it is public, `open_sandbox_port` makes it public, and `close_sandbox_port` makes it private again. If a tool this skill names is not among this chat's tools, say in one sentence that this connection cannot do that step and that the Prized dashboard (https://prized.dev/dashboard) can. Never open the dashboard or any browser yourself.

`pause_sandbox` keeps a sandbox for later when the person asks; it bills only for storage while paused. A sandbox also pauses itself after 15 idle minutes by default, background jobs included. `list_sandboxes` shows only the sandboxes made through this connection.

A sandbox is for a job with an end. For work that should run for hours, needs sudo, or should be there tomorrow, use a box (the prized-boxes skill).
