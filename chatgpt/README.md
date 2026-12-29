# Prized for ChatGPT and Codex

This folder is the Prized plugin for OpenAI's plugin directory, which ChatGPT and Codex share.

- [`mcp.json`](mcp.json): the hosted Prized MCP server, `prized`, at the URL written there and nowhere else. The person connects once, on Prized's own sign-in page (OAuth, Client ID Metadata Document). The entry holds `type` and `url` only: the desktop app and Codex drop a server whose entry has any other field. The server lives in prized-dev/doppel (`controlplane/core/src/mcp/`); its tool definitions are the source of truth for the parameter and result names the skills use.
- [`skills/`](skills/): four skills that tell the model which tools to call.

| Skill | What it does |
| --- | --- |
| `prized-get-started` | The onboarding skill (`onboardingSkill`): checks the account and its boxes, makes the first box when there is none, and ends with two things to try. It asks no question. |
| `prized-boxes` | Works on the person's boxes through the tools: commands and long jobs, files, pause and resume, new boxes, snapshots, ports. |
| `prized-sandboxes` | Runs code in throwaway sandboxes, and deletes them when the job is done. |
| `prized-remote-workspace` | Desktop app and Codex only: runs one `prized connect chatgpt --no-sign-in` command on the person's computer. The person signs the CLI in on Prized's page, and the command makes or picks the box. Its full form (set up, put or open a project on a box, a remote workspace) also adds the box to the app, opens a chat there and can copy the local project. Its copy-only form (`--no-open` added: copy a folder to a box, or the copy accepted before running something there) only copies the folder. Neither form copies a Codex or OpenAI sign-in: if Codex on the box asks for one, the person signs in there. |

What the skills do with money: when the person's own message asks for something (set up Prized, start a box, put this project on a box, run this in a sandbox, run the tests on my box), they do it without a second question, make the first box at the default size if the account has none and the request needs only a machine, wake the person's only box if the job needs it awake, and say that it bills while awake. They ask before they keep a box or a sandbox awake for a long job, unless the person already said so. They ask once when the request leaves a choice open (which of several boxes) or would do more than was asked (a bigger size, another box, or copying the local project to a box to run something there). The connect command runs only for setting up Prized and for putting, opening or copying a project on a box (copying alone uses its copy-only form); running something on a box always goes through the tools. An approval prompt from the app is never the person's request. They relay a refusal for money with the Billing page link (https://prized.dev/dashboard/billing), and never pay, pick a plan, quote prices or pass along a checkout link. They never ask for a password, a code or a key in the chat.

## Try it

**ChatGPT on the web or the phone, the server alone.** At [chatgpt.com/plugins](https://chatgpt.com/plugins), select the plus button, then **Add custom MCP server**, with the URL from `mcp.json` and OAuth. This tests the tools without the skills. While the server is not open to everyone, only accounts Prized has let in can connect.

**The whole plugin, in the ChatGPT desktop app or Codex.** This repo is a Codex marketplace ([`.agents/plugins/marketplace.json`](../.agents/plugins/marketplace.json)):

```bash
codex plugin marketplace add prized-dev/skills
codex plugin add prized@prized
```

The ChatGPT desktop app carries its own `codex`, at `/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex` on a Mac. Restart the app and install **Prized** from the Plugins Directory (a local source is on the Personal tab), connect it under **Settings > Plugins > MCPs** if installing did not, and start a new chat: one that was open before the server was ready may never get its tools.

**Headless.** [`run_chatgpt_plugin_headless.py`](../.github/scripts/run_chatgpt_plugin_headless.py) runs prompts through `codex app-server` against a fake Prized server and a fake CLI, and prints what the model asked and did. It costs model tokens only:

```bash
python3 .github/scripts/run_chatgpt_plugin_headless.py review --states running,paused --reps 3
python3 .github/scripts/run_chatgpt_plugin_headless.py setup routing --states none,running,paused,three
```

## Build the upload ZIP and check it

From the repository root:

```bash
python3 .github/scripts/build_chatgpt_plugin.py chatgpt prized-chatgpt.zip
python3 .github/scripts/check_chatgpt_plugin.py chatgpt --zip prized-chatgpt.zip
```

Upload `prized-chatgpt.zip`, never a ZIP of this folder. The build copies `plugin.json`, `mcp.json`, `skills/` and `assets/` to the ZIP's root, leaves this README out, and adds the OAuth settings the portal needs to the ZIP's `mcp.json` (`SUBMISSION_AUTH` in [`build_chatgpt_plugin.py`](../.github/scripts/build_chatgpt_plugin.py), their only copy). The check applies OpenAI's package rules and ours (no prices, plans or credit in the listing; the skills name only tools the server publishes; five positive and three negative review cases) and fails on a ZIP older than the folder. It prints the server's URL, whose host can never change once the plugin is published, and lists under "not ready to submit" what only blocks the submission, such as a demo video URL that is still a placeholder.

## Submit it

At [platform.openai.com/plugins](https://platform.openai.com/plugins), **Upload new or existing plugin**, choose the verified developer identity, and upload `prized-chatgpt.zip` (not **Skills only**, which drops the MCP settings).

1. **Metadata & Skills**: wait for the checks and the skill scans; fix findings here and upload a new ZIP with a new `version`.
2. **MCPs**: select `prized`, **Connect**, and check the URL and OAuth settings. Serve the portal's domain token as plain text at `https://<the MCP host or a parent>/.well-known/openai-apps-challenge`, then **Verify Domain**. Connect, sign in, and let **Scan Tools** finish.
3. **Review details**: the reviewer's credentials go there, never in the package: a demo account that signs in with a password, with one box named `demo` (running or paused; the cases cover both) and no sandboxes. Run all eight cases with it first.
4. **Submit for review**. If anything changed since the upload, raise `version`, rebuild and check the ZIP, and upload it first.

Review cases, the demo URL and release notes are read from `plugin.json` and are read-only in the portal.

## Next to the Claude Code plugin

The Claude Code plugin in [`../plugins/prized`](../plugins/prized) drives the `prized` CLI; this one drives the hosted server's tools. They share the rules on money, keys and other people's boxes: a change to those belongs in both. Raise `version` in `plugin.json` with every change, since a new upload needs a new version.
