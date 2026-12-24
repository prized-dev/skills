---
name: prized-boxes
description: Work on and manage the person's Prized boxes, their own cloud Linux machines that keep running with the laptop closed, through the Prized tools. Use when they ask to list or check on their boxes, start, pause, resume, resize, rename, move, copy or delete a box, run a command, a build, tests or a long job on one, read or write files on one, take or restore a snapshot, or share a port of one with teammates. No Prized tool copies a project or folder from the person's computer.
---

# Prized boxes

A box is a cloud Linux machine of the person's own (https://prized.dev), with sudo and its own disk. It bills while awake and only for its disk while paused. A new one pauses itself after sitting idle; the person can change how long, or turn that off.

## Rules

- Do what the person's message asks without asking first, even when it spends money: that message is their yes. This covers a box they asked for, waking their box to do what they asked on it, and a first box (`create_box` at the default size) when they have none and the request needs only a machine. Then say in one sentence what you did, and that the box bills while awake. Add that it pauses itself when idle only for a box you just made, or when `get_box` says so.
- Ask once, in one short question, only for what their message did not ask for: which box, when they have several and named none; a bigger size, another box, or a longer auto-pause window. "A box" means their box when they have exactly one, and a new one when they have none. An approval prompt from the app is not a question to the person, and never ask for the same thing twice.
- To run something of the project on this computer on their box ("run the tests on my box"), use `run_on_box` in the project's folder there: look once for a folder of the project's name in the home directory and under `~/code`. If it is not there, or they have no box, say so in one sentence and offer to `git clone` its repo on the box (or a new one) and run it there: that is more than they asked, so that one question is right.
- A project, repo or folder on the person's computer does not get to a box through these tools. Never paste, encode or write local files into `run_on_box` or `write_box_file` to move one, and do not call `create_box` for such a request: say that these tools cannot copy from their computer, and offer to `git clone` the project's repo on a box instead.
- `delete_box` and `delete_snapshot` cannot be undone. Call one only when the person asked to delete, after confirming the exact name with them in a message and saying what is lost. `resize_box` and `rebuild_box` restart the box and end its programs: when a job may be running, say so and ask first.
- Act only on the person's own boxes: `list_boxes` shows those and no others. The tools refuse a teammate's box; say that its owner has to do it.
- Never run a command again to check on it, and never create a box again because the first answer was not ready: check with `get_box_process` or `list_boxes`.
- Never ask for a password, a sign-in code or an API key in the chat, and never write one into a command or a file.
- Never quote prices from memory: link https://prized.dev/pricing. Relay a refusal for money or a spending limit as the tool words it, with the Billing page link it gives (https://prized.dev/dashboard/billing), and say the workspace owner does it when the message says so. Never retry the refused call, pay, pick a plan, or pass along a Stripe or checkout link.
- If this chat has no Prized tools, say in one sentence to ask again in a new chat. If a tool says Prized must be reconnected, say to reconnect it where the app lists its plugins.

## Steps

1. **Find the box.** `list_boxes` answers `boxes`, each with `name`, `state` (`running`, `paused`, `starting` and so on), `size` and `usable`. The other box tools take the `name` as `box`. Asked which account is connected, call `get_profile` too and give its email address. A paused box runs nothing: asked what runs on it, say it is paused rather than waking it. Asked what runs on a running box, report the person's own programs: Prized's services (process names starting with prized or doppel) are the machine's plumbing, and the machine's `uptime` is not the box's age; take its state from the tools.
2. **Run a command.** `run_on_box` with `box` and `command` (a shell line, run with `sh -c` in the home directory; `cwd` and `env` are optional). On a paused box it wakes the box first: your reply says you woke it. It waits up to `wait_seconds` (default 30, at most 40) and answers a `status`:
   - `exited`: done. Read `exitCode` and both `stdout` and `stderr` (many test runners report on stderr). A failed command is still a finished one.
   - `running`: still going, with a `processId`. Tell the person, then call `get_box_process` with `box`, `process_id` and `wait_seconds` 40, and repeat while it is still `running`. The command keeps running on the box between calls and after this conversation. Call `stop_box_process` (`box`, `process_id`) only when the person asks to stop it.
   - `not_started`: the box was paused or starting and did not wake in time, so nothing ran. Call `run_on_box` again in a few seconds; the wake is already under way.
   - `lost`: the box restarted and no longer knows the command; say how it ended is unknown.
   If a call fails saying the command may or may not have started, check before running it again (the error says how).
3. **Files.** `read_box_file` (`box`, `path`; for long text, read on from `nextOffset` with `offset`) and `write_box_file` (`box`, `path`, `content`; `encoding` `base64` for binary). Paths are relative to the home directory, or absolute. Use these two for a file the person names, never a shell line in `run_on_box`. Writing replaces a file whole and makes missing folders; a file they asked you to write is one they asked to replace, so write it without reading it first. Before overwriting any other file, read it and ask. Neither wakes a paused box: when the file is what they asked for, `resume_box` first without asking, and say you woke it. For a project in a repository, `git clone` it with `run_on_box`.
4. **Pause and resume.** `pause_box` (`box`). Files are kept; Nano through Small keep running programs too, Medium and larger end them, so say so when a job is running. `resume_box` (`box`); if `ready` is false, `list_boxes` shows when it is running.
5. **A new box.** `create_box` with `name` (theirs, or a short one you pick). Leave `size` at its default (`nano`, the smallest) unless they ask for another; pass `auto_pause_minutes` (30 to 10,080) only when they name a window. If `ready` is false, the box is still starting: do not create it again; `list_boxes` shows when it is running, and `run_on_box` answers `not_started` until then.
6. **Look closer.** `get_box` (`box`) answers one box in full: size, region, disk, when it pauses itself, and any change still under way. `get_box_metrics` (`box`, `hours`) answers how busy it has been and how full its disk is. Neither wakes the box.
7. **Change a box.** `rename_box` (`box`, `new_name`). `set_box_auto_pause` (`box`, `idle_minutes`). `resize_box` (`box`, `size`). `grow_box_disk` (`box`, `disk_gb`, the new total; a disk never shrinks again). `move_box` (`box`, `region`): a few minutes offline, and its IP address changes. Each answers at once: `get_box` shows when the change is done.
8. **Copy, rebuild, delete.** `fork_box` (`box`) makes an independent copy as a new box. `rebuild_box` (`box`) is only for a box whose machine was lost, when `get_box` says it can be rebuilt. `delete_box` (`box`) deletes the machine and its disk; its snapshots are kept, and once the box is gone these tools can no longer list or delete them, so when the snapshots should go too, delete those first. It answers an operation id, and `get_operation` says when the delete is done.
9. **Snapshots.** `create_snapshot` (`box`) saves a copy of a box's disk; `list_snapshots` shows them. `restore_snapshot` (`snapshot`) always makes a new box and never changes an existing one; keep the snapshot until the new box is running. `delete_snapshot` (`snapshot`).
10. **Share a port.** `share_box_port` (`box`, `port`) makes a link that only signed-in members of the person's workspace can open, such as for a dev server. `list_shared_ports` shows the links, and `unshare_box_port` (`box`, `port`) stops one.
11. **Environments.** `list_environments` shows the workspace's saved setups for new boxes, and `create_box` takes one by name (`environment`). `upgrade_box_environment` (`box`) moves a box to the latest version of its environment. One marked safe for third parties makes a box restricted for good: say so before you use it.
12. **Secrets on a box.** Only when the person asks for a named secret on a named box: `attach_secret_to_box` (`box`, `name` from `list_secrets`, `env_name`) and `detach_secret_from_box`. Programs on that box can then use the secret. Never ask for, type or print a secret's value: values are added in Prized, never here.

## What the tools do not do

No tool copies a project from the person's computer. No tool changes billing or members, creates a secret or sets its value, or makes a box's port public to the whole internet: those are in the Prized dashboard at https://prized.dev/dashboard. If a tool this skill names is not among this chat's tools, say in one sentence that this connection cannot do that step and that the dashboard can. Never open the dashboard or any browser yourself, and never ask the person to sign in somewhere so that you can.

## When you finish

Say what you ran and what it printed, what is still running on the box (with its `processId`), and whether the box is awake, since it bills while it is.
