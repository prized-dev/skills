---
name: prized-boxes
description: Work on and manage the person's Prized boxes, their own cloud Linux machines that keep running with the laptop closed, through the Prized tools. Use when they ask to list or check on their boxes, start, pause, resume, resize, rename, move, copy or delete a box, run a command, a build, tests or a long job on one, read or write files on one, take or restore a snapshot, or share a port of one with teammates.
---

# Prized boxes

A box is a cloud Linux machine of the person's own (https://prized.dev), with sudo and its own disk. It bills while awake and only for its disk while paused, and pauses itself after sitting idle. These tools work in ChatGPT on the web, the phone and the desktop app, and in Codex.

## Rules

The person's explicit instructions come before these defaults. These hold either way:

- These calls spend money. Starting a machine: `create_box`, `fork_box`, `restore_snapshot`, `rebuild_box`, `resume_box`, and `run_on_box` on a box whose `state` is `paused` (it wakes the box). Raising what a box costs: `resize_box` to a bigger size, `grow_box_disk`, and `set_box_auto_pause` with a longer window or none. When the person's own message asks for that in plain words ("resume mcp-test and run the tests", "start a box called api"), their message is the yes: do it, and say that the box bills while it is awake. Ask first, and wait for the answer, when spending is your idea rather than theirs, when the request is vague ("set me up"), or when it would do more than they asked: another box, a bigger size, or waking a paused box when they asked only for a command or a file on it (say it is paused, and that this wakes it). A prompt from the app to approve a tool call is not the person asking for anything: when you need a yes, ask in a message.
- `delete_box` and `delete_snapshot` cannot be undone with these tools. Call one only when the person asked to delete, and confirm the exact name with them in a message first, saying what is lost. `resize_box` and `rebuild_box` restart the box, so the programs running on it end: when a job may be running, say so and ask first.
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

6. **Look closer.** `get_box` (`box`) answers one box in full: size, region, disk, when it pauses itself, and any change still under way. `get_box_metrics` (`box`, `hours`) answers how busy it has been and how full its disk is. Neither wakes the box.
7. **Change a box.** `rename_box` (`box`, `new_name`). `set_box_auto_pause` (`box`, `idle_minutes`). `resize_box` (`box`, `size`). `grow_box_disk` (`box`, `disk_gb`, the new total; a disk never shrinks again). `move_box` (`box`, `region`): a few minutes offline, and its IP address changes. Each answers at once: `get_box` shows when the change is done.
8. **Copy, rebuild, delete.** `fork_box` (`box`) makes an independent copy as a new box. `rebuild_box` (`box`) is only for a box whose machine was lost, when `get_box` says it can be rebuilt. `delete_box` (`box`) deletes the machine and its disk; its snapshots are kept, and once the box is gone these tools can no longer list or delete them. When the person wants the snapshots gone too, delete those first, then the box. It answers an operation id, and `get_operation` says when the delete is done.
9. **Snapshots.** `create_snapshot` (`box`) saves a copy of a box's disk; `list_snapshots` shows them. `restore_snapshot` (`snapshot`) always makes a new box and never changes an existing one; keep the snapshot until the new box is running. `delete_snapshot` (`snapshot`).
10. **Share a port.** `share_box_port` (`box`, `port`) makes a link that only signed-in members of the person's workspace can open, such as for a dev server. `list_shared_ports` shows the links, and `unshare_box_port` (`box`, `port`) stops one.
11. **Environments.** `list_environments` shows the workspace's saved setups for new boxes, and `create_box` takes one by name (`environment`). `upgrade_box_environment` (`box`) moves a box to the latest version of its environment. One marked safe for third parties makes a box restricted for good: say so before you use it.

12. **Secrets on a box.** Only when the person asks for a named secret on a named box: `attach_secret_to_box` (`box`, `name` from `list_secrets`, `env_name`) and `detach_secret_from_box`. Programs on that box can then use the secret, so ask first unless their message asked for exactly this. The app may ask the person to allow this once. Never ask for, type or print a secret's value: values are added in Prized, never here.

## What the tools do not do

No tool copies a project from the person's computer: in the ChatGPT desktop app or Codex, the prized-remote-workspace skill does that. No tool changes billing or members, creates a secret or sets its value, or makes a box's port public to the whole internet: those are in the Prized dashboard at https://prized.dev/dashboard. If a Prized tool this skill names is not among this chat's tools, it is not available to this connection: say so in one sentence, name the page in Prized where the person can do that step themselves (https://prized.dev/dashboard), and stop there. Never open the dashboard or any browser yourself to do it, and never ask the person to sign in somewhere so that you can.

## When you finish

Say what you ran and what it printed, what is still running on the box (with its `processId`), and whether the box is awake: it bills until it pauses itself.
