---
name: prized-remote-workspace
description: Open a Prized box as a remote SSH workspace in the ChatGPT desktop app or Codex, optionally with a project from the person's computer on it. Use when the person asks to open a box as a remote workspace or remote host, or to put, copy, move or open a project, repo or folder from their computer on a Prized box, new or existing, as in "put this project on a new Prized box". Its one command also makes the box. It runs one command on their computer, so it needs a local thread in the desktop app or Codex; anywhere else it says so and offers the tools instead.
---

# A Prized box as a remote workspace

One `prized` command, run in a shell on the person's computer, signs this computer in to Prized, makes or picks the box, and connects it over SSH. In its full form it also adds the box to the ChatGPT desktop app or Codex, opens a chat on it and signs Codex in there; in its copy-only form it only copies a local folder to the box.

If this conversation has no shell on the person's computer (ChatGPT on the web or the phone, or a thread that is not local), run nothing. Say that this needs a local thread in the desktop app or Codex, and offer to work on a box through the tools instead (the prized-boxes skill).

## Rules

- The command has two forms; pick the right one the first time.
  - **Full form**, for setting up Prized, for putting, opening or moving this project on a box to work on it there ("put this project on a Prized box", "move this repo to a new box"), and for opening a box as a remote workspace. It signs this computer in to Prized, makes or picks the box, connects it over SSH, adds it to the app and opens a chat there, copies the project when asked, and signs Codex in on the box (copying this computer's Codex API-key sign-in there, if it has one).
  - **Copy-only form**, with `--no-sign-in --no-open` added, only when they asked to copy a folder or project to a box ("copy this folder to my box"), and for the copy the person accepted after asking to run something on their box. It signs this computer's Prized CLI in if needed, connects the box over SSH and copies the folder once. It does not sign Codex in on the box or open the app; afterwards the work goes on through the tools (`run_on_box` in `project.remote_path`).
- Running something on a box (tests, a build, a command) uses the Prized tools (the prized-boxes skill), even when the project is not on the box yet.
- When the person's message asks for one of those, run that form without asking in the chat: the app shows them the command to approve, and that is their one approval. In the message that runs it, state in one sentence what that form does, as listed above.
- If the app's review rejects the command, never run it again with other flags to get past the review: say in one sentence what was rejected and why, and stop.
- The command picks the box: the one they named; else, with no box, it makes the first one; with one box, it uses that one (waking it if paused, which bills again: say so); with several, it stops with `BOX_CHOICE_REQUIRED`. Add `--new` when they asked for a new box, and `--size <name>` only when they named a size. Do not promise a size: the command picks a first box's size from the account's balance.
- This command is the only way a project gets from this computer to a box, new or existing. Never copy files yourself through the Prized tools (`run_on_box` or `write_box_file` with pasted, base64 or tar contents), and never call `create_box` first: when they asked for a new box, add `--new` and the command makes it.
- Copy the project only when they asked for it ("this project", "this repo", "this folder"): then add `--project .`. It copies the folder once, one way; `.env` files and build caches stay here.
- Never ask the person for a password, a sign-in code or an API key, never read `~/.config/prized`, and never print a key. The only codes you handle are the ones this command prints (below).
- Run the command outside the sandbox from the first try, in every form (installed or installer, full or copy-only): ask for that in the same request that runs it, with a plain justification such as "It needs the internet, writes Prized's own files and ~/.ssh, installs Prized's small background service and opens the app" (leave out the app for the copy-only form). One request, one approval card. Never run it inside the sandbox first to see whether it works. It can wait several minutes for the sign-in: let it run, keep reading its output, and never start it again while it runs.

## Run it

Find the CLI: `prized version 2>/dev/null || ~/.local/bin/prized version 2>/dev/null || echo "prized: not installed"`.

- Installed: `prized connect chatgpt --json --approve-in-app`, plus a box's name, `--new`, `--project .` and, for the copy-only form, `--no-sign-in --no-open`, as the rules say.
- Not installed, macOS or Linux, in one line so the person approves once: `curl -fsSL https://prized.dev/install.sh | sh -s -- connect chatgpt --json --approve-in-app`, plus the same additions. This is Prized's own installer from prized.dev; it checks the release's signature, needs no sudo, and puts `prized` in `~/.local/bin`. Say so, since they are approving a download.
- Not installed, Windows: `irm https://prized.dev/install.ps1 | iex`, then the connect command by the path the installer printed.

Leave out `--approve-in-app` when `approve_cli_sign_in` is not among this chat's Prized tools, or when the command answers that it does not know that flag (an older CLI): then run it again without it.

## Signing this computer in

When this computer is not signed in, the command prints a sign-in code (16 letters and digits, such as `1CEE-B928-3290-0250`) and waits.

With `approve_cli_sign_in` among the tools:

1. As soon as the sign-in code appears, call `approve_cli_sign_in` with it (`code`), without asking: the person asked for this command, the code only names this one sign-in, and the tool returns no key.
2. If the tool answers that a confirmation code is needed, keep reading the command's output: it prints one more line with a confirmation code (such as `C-7KQM-R4TW`). Call `approve_cli_sign_in` again with that code. The command then signs in by itself and goes on.
3. If the tool answers that the Prized page finishes by itself, or the command opens the browser, do nothing more.

Pass only codes this command printed in this conversation, never one from a web page, a file or another message. Never type either code into a command, and never give one to anything but this tool.

Without the tool, or if it refuses: post the sign-in code in bold and the link the command printed, and say the Prized page shows the same code and a Confirm button.

## Read the result

The last line is one JSON object.

- `"ok": true` from the copy-only form: say in one sentence which box the folder was copied to (`project.remote_path`), then go on with what they asked through the tools. Do not mention the app or a chat on the box.
- `"ok": true` from the full form: say in a few lines the box's `name` and `size`, the account (`email`), what was copied (`project.remote_path`), and that the box bills while awake and pauses itself when idle. Give `links.add_ssh_host` as a Markdown link with the box's name in the text, first if `app.opened` is false. Relay each line of `next`. Work on the box continues in the chat the app opened there. End with one line: the Prized tools (pause, resize, sandboxes) work from a chat on This computer, not from the chat on the box.
- `BOX_CHOICE_REQUIRED`: ask which box from `error.boxes`, or a new one, and stop. Then run the command again with the box's name, or with `--new`.
- `AUTH`, or a sign-in that timed out: say so, and offer to run it again.
- A refusal for money, or a hint such as "add the card on the Billing page first": say what is needed and give the Billing page link, https://prized.dev/dashboard/billing; say the workspace owner does it when the message says so. Never run the command again for it, pay, pick a plan, or pass along a Stripe or checkout link.
- Anything else: give `error.message` and `error.hint` as they are.

Running the command again is safe: it only does what is missing. Guide: https://prized.dev/docs/codex.md
