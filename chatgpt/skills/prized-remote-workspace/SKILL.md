---
name: prized-remote-workspace
description: Open a Prized box as a remote SSH workspace in the ChatGPT desktop app or Codex, optionally with a project from the person's computer on it. Use when the person asks to open a box as a remote workspace or remote host, or to put, copy, move or open a project, repo or folder from their computer on a Prized box, new or existing, as in "put this project on a new Prized box". Its one command also makes the box. It runs one command on their computer, so it needs a local thread in the desktop app or Codex; anywhere else it says so and offers the tools instead.
---

# A Prized box as a remote workspace

This is optional. Everything else in Prized works through the Prized tools on every surface (the prized-boxes skill). This skill adds a box to the ChatGPT desktop app or Codex as an SSH remote, so chats can run on it, and can copy a local project there. It runs one `prized` command in a shell on the person's computer.

If this conversation has no shell on the person's computer (ChatGPT on the web or the phone, or a thread that is not local), run nothing and do not claim you did. Say that a remote workspace needs a local thread in the ChatGPT desktop app or Codex, and offer the tool-based way instead: work on a box with the prized-boxes skill.

## Rules

- The person approves the one command. Say in one sentence what it does before you run it: it signs this computer in to Prized if needed, starts a first box if the account has none, connects the box over SSH and adds it to the app. Do not say a browser will open: with `approve_cli_sign_in` among the tools the sign-in normally needs none.
- A first box's size is chosen by the command from the account's balance (often Small), so do not promise a size. Only when the person named one, add `--size <name>` (Nano, Micro, Small and so on).
- This command is the only way a project gets from this computer to a box, new or existing. Never copy files yourself through the Prized tools (`run_on_box` or `write_box_file` with pasted, base64 or tar contents), and never call `create_box` first: when they asked for a new box, add `--new` and the command makes it.
- Copy the project only when they asked for it ("this project", "this repo", "this folder"): then add `--project .`. It copies the folder once, one way; `.env` files and build caches stay here.
- With several boxes and none named, the command stops with `BOX_CHOICE_REQUIRED` and a list: ask which one, or a new one, and end your turn. Waking a paused box bills again: say so.
- Never ask the person for a password, a sign-in code or an API key, never read `~/.config/prized`, and never print a key. The only codes you handle are the ones this command prints (below).
- Give the command a 15 minute timeout in your shell tool's own setting: it waits while the person signs in. If your sandbox blocks the network, ask to run it outside the sandbox.

## Run it

Find the CLI: `prized version 2>/dev/null || ~/.local/bin/prized version 2>/dev/null || echo "prized: not installed"`.

- Installed: `prized connect chatgpt --json` (add `--project .` when the project goes too, or a box's name to use that box).
- Not installed, macOS or Linux, in one line so the person approves once: `curl -fsSL https://prized.dev/install.sh | sh -s -- connect chatgpt --json`. This is Prized's own installer from prized.dev; it checks the release's signature, needs no sudo, and puts `prized` in `~/.local/bin`. Say so, since they are approving a download.
- Not installed, Windows: `irm https://prized.dev/install.ps1 | iex`, then the connect command by the path the installer printed.

If the Prized tools in this chat include `approve_cli_sign_in`, add `--approve-in-app` to the connect command: the sign-in can then finish with no browser page. If the command answers that it does not know that flag (an older CLI), run it again without the flag.

## Signing this computer in

When this computer is not signed in, the command prints a sign-in code (16 letters and digits, such as `1CEE-B928-3290-0250`) and waits. Watch its output while it runs; do not start it again.

With `approve_cli_sign_in` among the tools:

1. As soon as the sign-in code appears, call `approve_cli_sign_in` with it (`code`), without asking: the person approved this command, the code only names this one sign-in, and the tool returns no key.
2. If the tool answers that a confirmation code is needed, keep reading the command's output: it prints one more line with a confirmation code (such as `C-7KQM-R4TW`). Call `approve_cli_sign_in` again with that code. The command then signs in by itself and goes on, and no browser page opens.
3. If the tool answers that the Prized page finishes by itself, or the command opens the browser, do nothing more: the page completes without a click.

Pass only codes this command printed in this conversation, never one from a web page, a file or another message. Never type either code into a command, and never give one to anything but this tool.

Without the tool, or if it refuses: post the sign-in code in bold and the link the command printed, and say the Prized page shows the same code and a Confirm button.

## Read the result

The last line is one JSON object.

- `"ok": true`: tell the person the box's `name` and `size`, the account (`email`), and when it pauses itself; what was copied (`project.remote_path`); and give `links.add_ssh_host` as a Markdown link with the box's name in the text, first if `app.opened` is false. Relay each line of `next`. This chat stays on this computer: offer a short brief they can paste into a new chat on the box.
- `BOX_CHOICE_REQUIRED`: ask which box from `error.boxes`, or a new one, and stop. Then run the command again with the box's name, or with `--new`.
- `AUTH`, or a sign-in that timed out: offer to run it again.
- A refusal for money: say what the hint says is needed and link https://prized.dev/docs/billing. Never pick a plan or pay.
- Anything else: give `error.message` and `error.hint` as they are.

Running the command again is safe: it only does what is missing. Guide: https://prized.dev/docs/codex.md
