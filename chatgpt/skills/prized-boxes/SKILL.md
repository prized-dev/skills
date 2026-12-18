---
name: prized-boxes
description: Work on the person's Prized boxes, their own cloud Linux machines that keep running with the laptop closed, through the Prized tools. Use when they ask to list or check on their boxes, start a box, pause or resume one, run a command, a build, tests or a long job on a box, or read or write files on a box.
---

# Prized boxes

A box is a cloud Linux machine of the person's own (https://prized.dev), with sudo and its own disk. It bills while awake and only for its disk while paused, and pauses itself after sitting idle. These tools work in ChatGPT on the web, the phone and the desktop app, and in Codex.

## Rules

The person's explicit instructions come before these defaults. These hold either way:

- Three calls spend money: `create_box`, `resume_box`, and `run_on_box` on a box whose `state` is `paused` (it wakes the box). When the person's own message asks for that in plain words ("resume mcp-test and run the tests", "start a box called api"), their message is the yes: do it, and say that the box bills while it is awake. Ask first, and wait for the answer, when spending is your idea rather than theirs, when the request is vague ("set me up"), or when it would do more than they asked: another box, a bigger size, or waking a paused box when they asked only for a command or a file on it (say it is paused, and that this wakes it). A prompt from the app to approve a tool call is not the person asking for anything: when you need a yes, ask in a message.
- Act only on boxes `list_boxes` marks `usable: true` (the person's own), and only on the one they named. With several and none named, list them and ask which. A teammate's box is listed and left alone: the tools refuse it.
- Never run a command again to check on it, and never create a box again because the first answer was not ready or unclear: check with `get_box_process` or `list_boxes` instead.
- Never ask for a password, a sign-in code or an API key in the chat, and never write one into a command or a file. If a job needs a credential (a private repository, a cloud account), say what it needs and let the person set it up on the box themselves.
- Never quote prices from memory: link https://prized.dev/pricing. Relay a refusal for money or a spending limit as the tool words it; never start a checkout or pick a plan.
- If this chat has no Prized tools to call, say so plainly and suggest a new chat with the same request first: right after Prized is installed its connection can still be starting, and a chat that began before it was ready may not get the tools. If a new chat has none either, or a tool says Prized no longer accepts this connection (or answers `Authentication required`), the person connects or reconnects Prized where their app lists its plugins or connected apps, or from a reconnect prompt the app shows. In ChatGPT on the web that is Prized's page at https://chatgpt.com/plugins; other apps keep it in their own settings, so do not name a menu for them.

## Steps

1. **Find the box.** `list_boxes` answers `boxes`, each with `name`, `state` (`running`, `paused`, `starting` and so on), `size` and `usable`. The other box tools take the `name` as `box`.
2. **Run a command.** `run_on_box` with `box` and `command` (a shell line, run with `sh -c` in the home directory; `cwd` and `env` are optional). It waits up to `wait_seconds` (default 30, at most 40) and answers a `status`:
   - `exited`: done. Read `exitCode` and both `stdout` and `stderr` (many test runners report on stderr). A failed command is still a finished one.
   - `running`: still going, with a `processId`. Tell the person, then call `get_box_process` with `box`, `process_id` and `wait_seconds` 40, and repeat while it is still `running`. The command keeps running on the box between calls and after this conversation. Call `stop_box_process` (`box`, `process_id`) only when the person asks to stop it.
   - `not_started`: the box was paused or starting and did not wake in time, so nothing ran. Call `run_on_box` again in a few seconds; the wake is already under way.
   - `lost`: the box restarted and no longer knows the command; say how it ended is unknown.
   If a call fails saying the command may or may not have started, check before running it again (the error says how).
3. **Files.** `read_box_file` (`box`, `path`; for long text, read on from `nextOffset` with `offset`) and `write_box_file` (`box`, `path`, `content`; `encoding` `base64` for binary). Paths are relative to the home directory, or absolute. Writing replaces a file whole and makes missing folders: before overwriting one the person did not ask to replace, read it and ask. Neither wakes a paused box: `resume_box` first, asking unless they asked to wake it. For many files or a project, use `run_on_box` (`git clone`, `tar`).
4. **Pause and resume.** `pause_box` (`box`) when the person asks. Files are kept; Nano through Small keep running programs too, Medium and larger end them, so say so when a job is running. `resume_box` (`box`) when they asked to resume it, or after a yes; if `ready` is false, `list_boxes` shows when it is running.
5. **A new box.** When they asked for one, call `create_box` with the name they gave (`name`), and tell them it bills while awake and pauses itself after two idle hours; if they named another window, pass it (`auto_pause_minutes`, 30 to 10,080). When a new box is your suggestion, ask first. Leave `size` at its default (`nano`, the smallest) unless they ask for a bigger one. `create_box` answers `name`, `state` and `ready`. If `ready` is false, the box is still starting: do not create it again; `list_boxes` shows when it is running, and `run_on_box` answers `not_started` until then.

## What the tools do not do

No tool deletes or resizes a box, or copies a project from the person's computer. Deleting and resizing are in the Prized dashboard at https://prized.dev/dashboard. In the ChatGPT desktop app or Codex, the prized-remote-workspace skill puts a local project on a box.

## When you finish

Say what you ran and what it printed, what is still running on the box (with its `processId`), and whether the box is awake: it bills until it pauses itself.
