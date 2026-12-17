---
name: prized-sandboxes
description: Run code, scripts, tests and untrusted or AI-generated code in Prized Sandboxes, throwaway cloud Linux machines that start in seconds and are deleted when the job is done, through the Prized tools. Use when the person asks to run something in a sandbox or a clean machine, run code somewhere other than their own computer, run copies in parallel, or check on, pause, resume or delete their Prized sandboxes.
---

# Prized Sandboxes

A sandbox is a Linux machine (Ubuntu, no sudo) that starts from a template in seconds, runs commands and holds files, and is deleted when the job is done. It bills while it runs and only for storage while paused. These tools work in ChatGPT on the web, the phone and the desktop app, and in Codex.

## Rules

The person's explicit instructions come before these defaults. These hold either way:

- Before the first `create_sandbox` or `fork_sandbox` in a conversation, ask and wait for a yes: "May I start a sandbox? It is deleted when the job is done." Asking for a sandbox is not that yes, and neither is a prompt to approve the tool call. For several at once, say how many.
- Delete every sandbox you started when the job is done, even when it failed (`delete_sandbox`).
- Act only on sandboxes you started in this conversation, or ones the person named. `list_sandboxes` can show sandboxes their apps and teammates made: leave those alone.
- Never ask for a password, a sign-in code or an API key in the chat, and never pass the person's secrets into a sandbox.
- Never quote prices from memory: link https://prized.dev/pricing. A refusal for money or for a limit: say what the message says and link https://prized.dev/docs/billing. Never start a checkout or pick a plan.

## Steps

1. Ask (above), and stop until the person answers.
2. `create_sandbox`, then `run_in_sandbox` with a shell line. Read the exit code and both output streams.
3. Files: `write_sandbox_file` to put a script or data in, `read_sandbox_file` to read a result.
4. The same setup in parallel: `fork_sandbox` copies a sandbox, files and all; run the job in each copy.
5. `delete_sandbox` each one, then report the results.

`pause_sandbox` and `resume_sandbox` keep a sandbox for later when the person asks; it bills only for storage while paused.

A sandbox is for a job with an end. For work that should keep running for hours, needs sudo, or should come back tomorrow, use a box (the prized-boxes skill).
