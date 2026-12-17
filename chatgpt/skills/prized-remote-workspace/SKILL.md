---
name: prized-remote-workspace
description: Set up a Prized box, a cloud Linux machine that stays on, as a remote SSH workspace in the ChatGPT desktop app (Codex), with this project or a folder open on it, so chats run on the box. Use in the ChatGPT desktop app when the user wants a remote machine, remote workspace, remote host or cloud dev box for Codex or for this app; asks to put, open, move or hand off this project or this chat on a Prized box (one they name or a new one) or a machine in the cloud, to work on it there; asks to set up, start with or connect Prized, or to add a Prized box to this app; or has just installed the Prized plugin.
---

# A Prized box as this app's remote workspace

A box is a cloud Linux machine of the user's own from Prized (https://prized.dev): sudo, its own disk, Codex already installed. One command sets it up as a remote workspace for this app, from any starting point:

```
prized connect chatgpt --json
```

It signs this computer in to Prized if it is not signed in (the user's browser opens; a new user makes an account there with Google or GitHub), creates the account's first box if it has none, connects the box to this computer over SSH, signs Codex in on the box, and asks this app to add the box and open a folder on it. You run the command; the user approves it and confirms in their browser. Nothing else is theirs to do, so don't hand them steps to run in a terminal.

This skill runs the `prized` CLI in a shell on the user's own computer. If you have no such shell in this conversation, run nothing and do not claim you did: say this needs a local thread in the ChatGPT desktop app or Codex.

## Rules

- The user's request to set this up is the yes for what the command does by default: signing in, starting the first box on an account that has none (Prized picks a size the balance runs comfortably, and the box pauses itself when idle), connecting it, and adding it to this app. Don't ask about those again. Say in one sentence what is about to happen, then run the command.
- Copy the project only when the user's words include it ("this project", "this repo", "put this on a box", "move this chat"): then add `--project .`. It copies the folder once, one way, with `.git`; `node_modules`, virtualenvs, build caches and `.env` files stay here. Otherwise connect without it, and offer the copy afterwards. A chat that is not in a project (the app gave it a folder of its own under `Documents/Codex`) has nothing to copy: don't offer, and say they can ask again from a project's chat.
- An account the user owns with exactly one box: the command uses that box, waking it when it is paused (`box.woken`), and says so; tell the user, since a woken box bills by the hour again. With more boxes, or one on a team account that may be a teammate's, and none named, the command stops and lists them (`BOX_CHOICE_REQUIRED`). Which box is the user's to say: ask once, with the list and the offer of a new one, and end your turn. A paused box bills at its awake rate again once it is woken: say so in the question.
- Ask before anything bigger than the default: a size the user did not ask for, a GPU box, secrets (`.env` files are never copied here), deleting anything.
- Never ask the user for a password, an API key or a sign-in code, never read `~/.config/prized`, and never print a key.
- Quote prices only from https://prized.dev/pricing.md, read at the time. Quote rates, not plans; for plans, link https://prized.dev/pricing. Never start a checkout or pass along a billing link.
- The command needs the network and writes outside this folder (`~/.ssh/config`, `~/.config/prized`). If your sandbox blocks it, ask to run it outside the sandbox. Give it a 15 minute timeout with your shell tool's own timeout setting, not a `timeout` prefix in the command (the user approves the line as written): it waits while the user signs in.

## 1. Run it

Find the CLI with one command that does not fail when it is missing (a failed command shows as an error in the app): `prized version 2>/dev/null || ~/.local/bin/prized version 2>/dev/null || /usr/local/bin/prized version 2>/dev/null || echo "prized: not installed"`.

- **Installed.** Run `prized connect chatgpt --json`, with `--project .` when the project goes too.
- **Not installed, macOS or Linux.** Install it and connect in one line, so the user approves once (the installer runs the command after `--` once it is done, with `--project .` added when the project goes too):

  ```
  curl -fsSL https://prized.dev/install.sh | sh -s -- connect chatgpt --json
  ```

  The installer is Prized's own, from prized.dev: it checks the release's signature and puts `prized` in `~/.local/bin` (or `/usr/local/bin`), with no sudo. Say that in your one sentence, since the user is approving a download.
- **Not installed, Windows.** Run `irm https://prized.dev/install.ps1 | iex`, then `prized connect chatgpt --json` by the path the installer printed.

Before you run it, tell the user in one sentence that their browser may open: for the Prized sign-in, where a new account starts, and then for OpenAI to sign Codex in on the box.

**The sign-in code.** When this computer is not signed in, the command prints a line like `confirm CLI login code 14FE-D2EF-C014-12C4 there` and the sign-in link, then waits for the user. The Prized page asks them to check that its code matches this one, and they cannot see the command's output. So watch the output while the command runs (check back after a second or two, not after a long wait), and the moment that line appears, post one short message: the code in bold, the link as a Markdown link, and that the Prized page will show the same code. Then keep waiting for the command to finish. If the link did not open a page, that link is how they sign in.

To use a box they named: `prized connect chatgpt <box> --json`. For another box beside the ones they have: `--new`, with `--size <size>` and `--auto-pause <window>` only if they asked for one.

## 2. Read the result

The last line of output is one JSON object.

With `"ok": true`:

- `box`: its `name`, `size`, `auto_pause_minutes`, `created` (true when this run started it) and `woken` (true when it was paused and this run woke it). `email` is the Prized account.
- `project.remote_path`: the folder on the box the app opens.
- `app.opened`: true means this app was asked to add the box and open that folder, and is doing it now: the user is already looking at it. False means it was not: the user opens `links.add_ssh_host`.
- `codex.status`: how Codex on the box is signed in (`signed_in`, `copied_api_key`, `browser_sign_in`), or `manual` when that is still to do.
- `next`: what is left for the user, in plain words. Often empty.

Then tell the user, in a few lines:

1. The box: its name and size, that it is on their account (`email`), and when it pauses itself. A box bills by the hour while awake and only for its disk while paused; link https://prized.dev/pricing for the rates rather than quoting them from memory.
2. What is on it: the project's folder if you copied it, and what stayed here.
3. The link, always, as a Markdown link they can click now or later, with the box's name in the text and `links.add_ssh_host` as the target, copied exactly as the JSON has it and with nothing around it: `[Open plum in Codex](codex://settings/connections/ssh/add?name=plum&...)`. When `app.opened` is false, this link is the step that adds the box: put it first.
4. Each line of `next`. If the app asks them to sign in to Codex on the box or to trust the folder, that is expected: the box runs its own Codex. On macOS, when you ran the installer in this conversation or `box.created` is true, add one sentence: macOS may show a notice that `prizedd` can run in the background, which is Prized's connection service keeping the box reachable from this computer, so there is nothing to do. You cannot see that notice yourself, so say it either way.
5. What to do next: start a chat in the box's project (the link opens one). Work there runs on the box. This chat stays on this computer: no command moves it, so if they want to carry on there, offer a short brief of where things stand that they can paste into the new chat.

With `"ok": false`, read `error.code`:

- `BOX_CHOICE_REQUIRED`: `error.boxes` lists the account's boxes. Ask which one, or a new one, and stop. Then run the command again with the box's name, or with `--new`.
- `AUTH`, or a sign-in that timed out: the browser step was not finished. Offer to run it again.
- A refusal for money (`CONFLICT` or `CHECK_FAILED` with a billing hint): say what the hint says is needed. Never pick a plan or pay for them.
- Anything else: give them `error.message` and `error.hint` as they are.

A network error from inside your sandbox is not a sign-in problem: run the command outside the sandbox.

## 3. Afterwards

Running the command again is safe: it keeps the sign-in and the box, and only does what is missing. `prized connect chatgpt <box> --project .` later puts another project on the same box and opens it.

For everything else on a box (long jobs, Codex working there with the laptop closed, pausing, resizing, what it costs, deleting), use the prized-boxes skill. Guide: https://prized.dev/docs/codex.md
