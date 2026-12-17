---
name: prized-boxes
description: Work on the person's Prized boxes, their own cloud Linux machines that keep running with the laptop closed, through the Prized tools. Use when they ask to list or check on their boxes, start a box, pause or resume one, run a command, a build, tests or a long job on a box, or read or write files on a box.
---

# Prized boxes

A box is a cloud Linux machine of the person's own (https://prized.dev): sudo, its own disk, no maximum run time. It bills while it runs and only for its disk while paused, and it pauses itself after sitting idle. These tools work in ChatGPT on the web, the phone and the desktop app, and in Codex.

## Rules

The person's explicit instructions come before these defaults. These hold either way:

- Ask first, and wait for a yes, before anything that spends money: `create_box`, `resume_box`, and `run_on_box` on a box that is paused (the command wakes it). A prompt to approve a tool call is not that yes: ask in a message.
- Act only on the person's own boxes, and only on the one they named. With several boxes and none named, list them and ask which. Never pause or change a box they did not ask about.
- Never ask for a password, a sign-in code or an API key in the chat, and never write one into a command or a file. If a job needs a credential (a private repository, a cloud account), say what it needs and let the person set it up on the box themselves.
- Never quote prices from memory: link https://prized.dev/pricing. A refusal for money: say what the message says is needed and link https://prized.dev/docs/billing. Never start a checkout or pick a plan.

## Steps

1. **Find the box.** Call `list_boxes`: each box's name, size and state. If Prized is not connected, the prized-get-started skill covers it.
2. **Run commands.** Call `run_on_box` with the box and a shell line. It waits for a while, then answers either with the output and exit code, or with `running` and a process id. For `running`:
   - tell the person it is still going, then call `get_box_process` with that id to wait again and read the output so far. Repeat until it ends, or until the person moves on;
   - the command keeps running on the box between calls and after this conversation; `get_box_process` finds it later;
   - call `stop_box_process` only when the person asks to stop it.
   Read the exit code and both output streams: many test runners report on stderr. A failed command is still a finished one.
3. **Files.** `read_box_file` reads one, `write_box_file` writes one. Writing replaces a file: before overwriting one the person did not ask to replace, read it and ask. For many files or a whole project, use `run_on_box` (`git clone`, `tar`).
4. **Pause and resume.** `pause_box` when the person asks: compute stops, the disk stays, and on bigger sizes running programs stop, so say so when a job is running. `resume_box` only after a yes.
5. **A new box.** Ask for a name and say it pauses itself when idle; leave the size to the default unless they ask for one. On a yes, call `create_box`. If the result says it is still starting, `list_boxes` shows when it is running.

## What the tools do not do

Deleting or resizing a box, and copying a project from the person's computer, are not tools here. Point to the dashboard at https://prized.dev/dashboard for deleting or resizing. In the ChatGPT desktop app or Codex, the prized-remote-workspace skill puts a local project on a box.

## When you finish

Say what you ran and what it printed, what is still running on the box (with its process id), and whether the box is awake: it bills until it pauses itself.
