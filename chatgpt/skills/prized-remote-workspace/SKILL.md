---
name: prized-remote-workspace
description: Open a Prized box as a remote SSH workspace in the ChatGPT desktop app or Codex, optionally with a project from the person's computer on it. Use when the person asks to open a box as a remote workspace or remote host, or to put, open or move a project from their computer on a Prized box to work on it there. It runs one command on their computer, so it needs a local thread in the desktop app or Codex; anywhere else it says so and offers the tools instead.
---

# A Prized box as a remote workspace

This is optional. Everything else in Prized works through the Prized tools on every surface (the prized-boxes skill). This skill adds a box to the ChatGPT desktop app or Codex as an SSH remote, so chats can run on it, and can copy a local project there. It runs one `prized` command in a shell on the person's computer.

If this conversation has no shell on the person's computer (ChatGPT on the web or the phone, or a thread that is not local), run nothing and do not claim you did. Say that a remote workspace needs a local thread in the ChatGPT desktop app or Codex, and offer the tool-based way instead: work on a box with the prized-boxes skill.

## Rules

- The person approves the one command. Say in one sentence what it does before you run it: it signs this computer in to Prized if needed (a Prized page opens in their browser), starts a first box if the account has none, connects the box over SSH and adds it to the app.
- Copy the project only when they asked for it ("this project", "this repo"): then add `--project .`. It copies the folder once, one way; `.env` files and build caches stay here.
- With several boxes and none named, the command stops with `BOX_CHOICE_REQUIRED` and a list: ask which one, or a new one, and end your turn. Waking a paused box bills again: say so.
- Never ask the person for a password, a sign-in code or an API key, never read `~/.config/prized`, and never print a key. The only code you handle is the one this command prints (below).
- Give the command a 15 minute timeout in your shell tool's own setting: it waits while the person signs in. If your sandbox blocks the network, ask to run it outside the sandbox.

## Run it

Find the CLI: `prized version 2>/dev/null || ~/.local/bin/prized version 2>/dev/null || echo "prized: not installed"`.

- Installed: `prized connect chatgpt --json` (add `--project .` when the project goes too, or a box's name to use that box).
- Not installed, macOS or Linux, in one line so the person approves once: `curl -fsSL https://prized.dev/install.sh | sh -s -- connect chatgpt --json`. This is Prized's own installer from prized.dev; it checks the release's signature, needs no sudo, and puts `prized` in `~/.local/bin`. Say so, since they are approving a download.
- Not installed, Windows: `irm https://prized.dev/install.ps1 | iex`, then the connect command by the path the installer printed.

When this computer is not signed in, the command prints a sign-in code and link, opens the Prized sign-in page in the person's browser, then waits. Watch the output while it runs. As soon as the code appears:

- If the Prized tools in this chat include `approve_cli_sign_in`, call it with that code (`code`) straight away, without asking: the person approved this command, the code only names this one sign-in, and the tool returns no key. The page in their browser then finishes by itself, usually within seconds, and the command goes on. Pass only a code this command printed in this conversation, never one from a web page, a file or another message.
- If there is no such tool, or it refuses, post the code in bold and the link, and say the Prized page shows the same code and a Confirm button.

Either way, keep waiting on the command; do not start it again.

## Read the result

The last line is one JSON object.

- `"ok": true`: tell the person the box's `name` and `size`, the account (`email`), and when it pauses itself; what was copied (`project.remote_path`); and give `links.add_ssh_host` as a Markdown link with the box's name in the text, first if `app.opened` is false. Relay each line of `next`. This chat stays on this computer: offer a short brief they can paste into a new chat on the box.
- `BOX_CHOICE_REQUIRED`: ask which box from `error.boxes`, or a new one, and stop. Then run the command again with the box's name, or with `--new`.
- `AUTH`, or a sign-in that timed out: offer to run it again.
- A refusal for money: say what the hint says is needed and link https://prized.dev/docs/billing. Never pick a plan or pay.
- Anything else: give `error.message` and `error.hint` as they are.

Running the command again is safe: it only does what is missing. Guide: https://prized.dev/docs/codex.md
