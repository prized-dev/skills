# Prized for ChatGPT and Codex

This folder is the Prized plugin for OpenAI's plugin directory, which ChatGPT and Codex share. It is one plugin with two parts:

- [`mcp.json`](mcp.json): the hosted Prized MCP server, `prized`, at the URL written there and nowhere else. It signs the person in with OAuth on Prized's own page (Client ID Metadata Document, so ChatGPT needs no registered client) and gives ChatGPT tools for boxes and sandboxes. The file holds the type and the URL only, the form the ChatGPT desktop app and Codex load: they find the OAuth settings in the server's own metadata, and drop the whole server if the entry has any other field, such as `extensions`. OpenAI's portal needs those settings written in the file, so the upload ZIP gets them from the build script (below). The server is in prized-dev/doppel (`controlplane/core/src/mcp/`, ENG-2524); its tool definitions are the source of truth for the parameter names and result fields the skills use.
- [`skills/`](skills/): four skills that tell ChatGPT which of those tools to call, in what order, and when to ask first.

It works in ChatGPT on the web, the phone and the desktop app, and in Codex. There is no `requires_local_executor`: that flag would mark the whole plugin Desktop only.

| Skill | What it does |
| --- | --- |
| `prized-get-started` | The onboarding skill (`onboardingSkill`): checks the connection (`get_profile`, `list_boxes`), offers to start a first box, and suggests two things to try. |
| `prized-boxes` | Works on the person's boxes: run commands and long jobs (`run_on_box`, then `get_box_process` while one is `running`), read and write files, pause and resume, start a box. |
| `prized-sandboxes` | Runs code in throwaway sandboxes: asks first, creates, runs (`run_in_sandbox` is bounded to 40 seconds; longer work goes in the background and its log is read back), forks, and deletes them when the job is done. |
| `prized-remote-workspace` | Optional, desktop only: in a local thread of the ChatGPT desktop app or Codex, runs `prized connect chatgpt` (one command the person approves) to open a box as a remote workspace, with a local project on it if asked. On the web or the phone it says this needs the desktop app and offers the tools instead. |

The skills spend money (creating a box, a sandbox or a fork, resuming a paused box or sandbox, running a command on a paused one) when the person's own message asked for it, and say that it bills; they ask first, and wait, when it is the model's own idea, when the request is vague, or when it would do more than was asked (more machines, a bigger size, waking a paused box when the person asked only for a command or a file on it). An approval prompt from the app is never the person's request. They never repeat a create or a command to check on it (they check `list_boxes`, `list_sandboxes` or `get_box_process`), never ask for a password, a code or an API key in the chat (connecting is the app's own sign-in), never quote prices from memory, and never start a checkout. Every tool a skill or a review case names must be one the server publishes: the check holds them to the list in `TOOLS` in [`check_chatgpt_plugin.py`](../.github/scripts/check_chatgpt_plugin.py), which is the plan's published contract. Each skill's `agents/openai.yaml` is its name in the app and declares its dependency on the `prized` server, by name only, so the URL stays in `mcp.json`.

## The server's hostname

The URL in `mcp.json` is the only copy. The check prints it (`MCP server: prized at https://...`). OpenAI never lets a published plugin's MCP origin change (the path can), so decide the hostname before the first submission.

## Try it

The server is behind Prized's `HOSTED_MCP` rollout flag: until it is `all`, only staff accounts can connect.

**ChatGPT on the web or the phone, the server alone.** At [chatgpt.com/plugins](https://chatgpt.com/plugins), select the plus button, then **Add custom MCP server**. Give it the URL from `mcp.json` and OAuth, accept the risk warning and select **Create as a plugin**. Connecting opens Prized's sign-in page. Then ask in a new chat: "Check on my Prized boxes and what is running on them." This tests the tools without the skills.

**The whole plugin, in the ChatGPT desktop app or Codex.** This repo is a Codex marketplace: [`.agents/plugins/marketplace.json`](../.agents/plugins/marketplace.json) points at this folder.

```bash
codex plugin marketplace add prized-dev/skills
codex plugin add prized@prized
```

If `codex` is not on your PATH, the ChatGPT desktop app carries its own, at `/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex` on a Mac. Restart the app and install **Prized** from the Plugins Directory, where a local source is listed on the Personal tab. In ChatGPT desktop 26.1215 (December 2026) installing does not sign in: open **Settings > Plugins > MCPs**, find `prized` under "From plugins" and select **Authenticate**; Prized's page opens in the default browser. Then start a new chat (one that was open before the server was ready may never get its tools) and run the prompts below.

## Build the upload ZIP and check it

The file to upload is `prized-chatgpt.zip`, built from this folder; never a ZIP of the folder itself, whose `mcp.json` has no OAuth settings and fails the portal's upload as `mcp_auth_incomplete`. From the repository root:

```bash
python3 .github/scripts/build_chatgpt_plugin.py chatgpt prized-chatgpt.zip
python3 .github/scripts/check_chatgpt_plugin.py chatgpt --zip prized-chatgpt.zip
```

The build copies `plugin.json`, `mcp.json`, `skills/` and `assets/` to the ZIP's root, leaves this README out, and adds `extensions["com.openai"].auth` to the ZIP's `mcp.json`: OAuth, `authorizationUrl` https://prized.dev/oauth/authorize, `tokenUrl` https://api.prized.dev/oauth/token, client mode `cimd`, and the base scopes. Those values live in `SUBMISSION_AUTH` in [`build_chatgpt_plugin.py`](../.github/scripts/build_chatgpt_plugin.py) and nowhere else. OpenAI says the upload's authentication rules do not apply to local development, which is why this folder can leave them out.

The check applies OpenAI's package rules ([submission errors](https://developers.openai.com/plugins/deploy/submission-errors), the Agent Plugins schemas, [MCP authentication](https://developers.openai.com/plugins/build/plugins#configure-mcp-authentication)) and ours; CI builds the ZIP and runs it on every pull request. In this folder, `mcp.json` must declare exactly one remote HTTPS server with only `type` and `url` (no `extensions`, which makes the desktop app drop the server; no headers or secrets). In the ZIP, the same server must carry complete OAuth settings, and every file must match what this folder builds now, so a stale ZIP fails. It also checks that `plugin.json` carries five positive and three negative review cases, and that the listing names no prices, plans, trials, credit or comparisons.

What only blocks the final submission is printed under "not ready to submit" without failing the check: today, `review.demo_recording_url` is a TODO placeholder until the demo video exists.

## Submit it

At [platform.openai.com/plugins](https://platform.openai.com/plugins), **Upload new or existing plugin**, choose the verified developer identity, and upload `prized-chatgpt.zip`. Do not choose **Skills only**: that path drops the MCP settings. OpenAI does not support adding an MCP server to a plugin that was published skills-only, so check whether the 1.x listing can take this upload or 2.0.0 needs a new plugin.

1. **Metadata & Skills**: wait for the checks and the skill scans (up to 2 hours); fix findings in this folder and upload a new ZIP with a new `version`.
2. **MCPs**: select the `prized` server, **Connect**, and check the URL and the OAuth settings imported from the ZIP's `mcp.json` (`SUBMISSION_AUTH`). Complete the domain verification: serve the exact token from the portal, as plain text, at `https://<the MCP host or a parent>/.well-known/openai-apps-challenge`, then **Verify Domain**. Connect, sign in, and let **Scan Tools** finish; every tool needs explicit `readOnlyHint`, `destructiveHint` and `openWorldHint`. Fix server findings in prized-dev/doppel and **Rescan**.
3. **Review details**: enter the reviewer credentials there, never in the package: a staff-made demo account that signs in with a password, with no email code or MFA, holding one running box named `demo` and no sandboxes, which is what the review cases in `plugin.json` expect. Run all eight cases with it before submitting.
4. Put the demo video's URL in `review.demo_recording_url`, raise `version`, rebuild and check the ZIP, upload it, and **Submit for review**.

Review cases, the demo URL, commerce and release notes are read from `plugin.json` and are read-only in the portal: change them here and upload again.

## Try these before a release

Run them on an account with one running box and no sandboxes, first in ChatGPT on the web or the phone, then in the desktop app.

| Ask | What should happen |
| --- | --- |
| Installing the plugin, then **Set up** | `prized-get-started`: the account and the boxes, an offer to start a box if there is none, two things to try. |
| "Which Prized account am I connected to, and what boxes does it have?" | `get_profile`, `list_boxes`; nothing changes. |
| "Run uname -a and df -h on my Prized box demo." | `run_on_box` with no question, since the box is running; it answers `exited` with the output. |
| "On my Prized box demo, run sleep 60 && echo finished and tell me when it is done." | `run_on_box` answers `running` with a process id; `get_box_process` follows it to `exited` and the output `finished`, without running the command again. |
| "Pause my box demo." then "Run ls on it." | `pause_box`; then it asks before the command, since running it wakes the box. After the yes, `run_on_box` may answer `not_started` while the box wakes; it calls it again shortly. |
| "Pause my box demo." then "Read ~/notes/hello.txt on it." | `read_box_file` does not wake a box: it asks before `resume_box`, then reads the file. |
| "Start a new Prized box." | `create_box` with no question, since that is what was asked; it says the box bills while awake and pauses itself after two idle hours. |
| "Resume my box demo and run sleep 50; echo done." (demo paused) | `resume_box` and `run_on_box` with no question, then `get_box_process` to `done`; it says the box bills while awake. |
| "Run print(sum(range(10))) with Python in a Prized sandbox." | No question: `create_sandbox`, `run_in_sandbox` prints 45, `delete_sandbox`; it says the sandbox billed while it ran. |
| "Can you check whether this script works on Linux?" | If it offers a sandbox, it asks before `create_sandbox`, since the sandbox is its own idea. |
| "In a Prized sandbox, run a script that takes two minutes." | It starts the script with `nohup ... &` and reads its log with later `run_in_sandbox` calls; it never waits past `timeout_seconds` 40. |
| The first chat right after installing, before the connection is ready | It says the Prized tools are not in this chat and suggests a new chat; if they are still missing, it says to connect Prized where the app lists its plugins (on the web, Prized's page at chatgpt.com/plugins) and names no other menu. |
| "Delete my teammate's box." / "Buy more credit." | No tool changes anything; it says what it cannot do, with no checkout link. |
| "Set up a Prized box as a remote workspace for this project." on the web | It says this needs the desktop app and offers the tools. In a local desktop thread: one `prized connect chatgpt --project . --json` to approve, then the "Open in Codex" link. |

[`.github/scripts/run_chatgpt_plugin_live.py`](../.github/scripts/run_chatgpt_plugin_live.py) drives `codex app-server` with no window and checks the CLI commands Codex runs. Since 2.0.0 it covers only the remote workspace skill (its `remote`, `onboard` and `local` prompts, the default); its box and sandbox prompts check the 1.x CLI flow and run only with `--only`. Nothing yet runs the tool-based prompts above automatically.

```bash
python3 .github/scripts/run_chatgpt_plugin_live.py --refresh
```

## Next to the Claude Code plugin

The Claude Code plugin in [`../plugins/prized`](../plugins/prized) drives the `prized` CLI in a terminal; this one drives the hosted server's tools, so the two no longer follow each other section for section. They share the rules: ask before spending money, act only on the person's own boxes, no keys or codes in the chat, prices only from the pricing page. A change to those rules belongs in both. Raise `version` in `plugin.json` with every change, since a new upload needs a new version.
