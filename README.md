# Prized plugin for coding agents

Give your coding agent computers in the cloud. With the Prized plugin, Claude Code puts your project on a [Prized](https://prized.dev) box, a Linux machine that stays on, and keeps working there with your laptop closed. It also runs code, tests and agents in Prized Sandboxes, microVMs that start in seconds and are deleted when the job is done.

The plugin is in [`plugins/prized`](plugins/prized): its [README](plugins/prized/README.md) says what it does, what it runs and what it sends where.

## Install

In Claude Code, add this repo as a plugin marketplace and install the plugin:

```text
/plugin marketplace add prized-dev/skills
/plugin install prized@prized
```

Or, for Claude Code, Cursor, Codex, GitHub Copilot CLI and VS Code at once:

```bash
npx plugins add prized-dev/skills
```

## ChatGPT and Codex

[`chatgpt/`](chatgpt/) is a separate plugin for OpenAI's plugin directory, which ChatGPT and Codex share. It connects ChatGPT to Prized's hosted MCP server (signing in on Prized's own page) and adds skills that use its tools: work on your boxes, run code in sandboxes, and a getting-started skill. It works in ChatGPT on the web, the phone and the desktop app, and in Codex; one optional skill opens a box as a remote workspace in the desktop app. To test it, add the server as a custom MCP server in ChatGPT, or install the whole plugin in the ChatGPT desktop app or Codex from this repo's Codex marketplace:

```bash
codex plugin marketplace add prized-dev/skills
codex plugin add prized@prized
```

[`chatgpt/README.md`](chatgpt/README.md) covers testing, building the upload ZIP with `.github/scripts/build_chatgpt_plugin.py` (the ZIP it writes is the only file to upload, never a ZIP of the folder) and submitting it.

## This repository

- `plugins/prized/`: the plugin, and only the plugin: its manifests, skills, icon, README and license.
- `.claude-plugin/marketplace.json`: the marketplace that lists it.
- `chatgpt/`: the separate ChatGPT and Codex plugin (`mcp.json` for the hosted server, and skills), outside `plugins/prized` so it never changes the Claude plugin. `.agents/plugins/marketplace.json` lists it for Codex.
- `.github/`: the checks that run on every pull request. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[Apache-2.0](LICENSE)
