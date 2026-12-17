---
name: prized-get-started
description: Set up Prized and show what it can do, through the Prized tools. Use right after the Prized plugin is installed, when the person asks to set up, connect or get started with Prized, or asks what Prized can do for them.
---

# Get started with Prized

Prized (https://prized.dev) gives the person cloud Linux machines. A box is a dev machine of their own that keeps running with the laptop closed and pauses itself when idle. A sandbox is a throwaway machine for running code, deleted when the job is done. This works the same in ChatGPT on the web, the phone and the desktop app, and in Codex, through the Prized tools.

The person's explicit instructions come before these steps. The rules on money and sign-in hold either way.

## Steps

1. Call `get_profile`. It answers the account's `email` and `name`, and a `nickname` that names the workspace (`Prized: <workspace>`). If it fails because Prized is not connected, or says to reconnect, say that connecting is ChatGPT's own Prized sign-in (the person signs in, or makes an account, on Prized's page), and stop until they have done it. Never ask for a password, a sign-in code or an API key in the chat, and never pass one to a tool.
2. Call `list_boxes`. It answers `boxes`, each with `name`, `state`, `size` and `usable` (false for a teammate's box, which the tools leave alone).
3. Tell the person, in a few lines: the account and workspace they are connected to, and each of their boxes with its name, size and state.
4. With no box of their own, offer to start one, and wait for a yes: a box costs money while it runs. Ask for a name, or offer one, and say it pauses itself after two idle hours. On a yes, call `create_box` with `name` (leave `size` at its default unless they ask). If its answer has `ready` false, the box is still starting: say so, and do not create it again; `list_boxes` shows when it is running.
5. Offer two things to try, picked from what they have. For example:
   - with a running box: "Run `uname -a` on my box <name>", or "Clone <a repo> on my box and run its tests";
   - "Run a Python script in a Prized sandbox".

Then follow the prized-boxes or prized-sandboxes skill for what they choose.

In the ChatGPT desktop app or Codex, add one line: they can also open a box as a remote workspace for a project on their computer (the prized-remote-workspace skill). It is optional; everything above works without it.

## When something is refused

- A refusal for money (an empty balance, a size the account cannot run, the connection's daily spending limit): relay the tool's message, which says what is needed and links https://prized.dev/docs/billing where that applies. Never start a checkout, pass along a payment link or pick a plan for them.
- Any other error: give the message as it is, and what the person can do next.
- Never quote prices from memory: if they ask what something costs, link https://prized.dev/pricing.
