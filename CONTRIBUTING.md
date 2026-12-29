# Contributing

Issues and pull requests are welcome.

## The plugin

The plugin is `plugins/prized/`: its manifests (`.claude-plugin/plugin.json`, `.cursor-plugin/plugin.json`, the portable `plugin.json`), its two skills, icon, README and license. `.claude-plugin/marketplace.json` at the root lists it. Pull requests are welcome for all of it and for `.github/`.

Both skills are maintained here, written for Claude Code and the `prized` CLI. Keep them short and send Claude to Prized's docs for what changes (prices, limits, API routes). Claude's plugin directory holds or blocks a plugin for a few patterns, and the checks below keep them out:

- Only Markdown, text, JSON, YAML and images in `plugins/prized/`: no scripts, and nothing starting with `#!`.
- No download piped into a shell in a skill: Claude gives the user the CLI's install line to run themselves.
- No API key read from the user's environment, in a skill or the README: the CLI keeps the key.

Raise `version` in all three manifests with every change to the plugin, or installed copies won't update. Before you open a pull request:

```sh
python3 -m unittest discover -s .github/scripts
npx -y @anthropic-ai/claude-code@2.1.310 plugin validate --strict .
npx -y @anthropic-ai/claude-code@2.1.310 plugin validate --strict plugins/prized
```

CI runs the same checks. Never commit a key, a `.env` file or a token.

## The ChatGPT and Codex plugin

`chatgpt/` is a separate plugin for OpenAI's plugin directory: its own `plugin.json`, an `mcp.json` that declares Prized's hosted MCP server (type and URL only, the form the ChatGPT desktop app loads), and skills that use the server's tools ([how it fits together](chatgpt/README.md)); `.agents/plugins/marketplace.json` lists it for Codex. A change to it never changes the Claude plugin. Raise `version` in `chatgpt/plugin.json` with every change. The same rules apply (text and images only, no keys from the environment), except that the remote workspace skill runs Prized's own installer line on the user's approval. So do OpenAI's (one remote server with OAuth and no secrets, five positive and three negative review cases, no prices, plans, trials or credit in the listing) and ours (the skills name Codex, never Claude, and only tools the server publishes, as listed in `.github/scripts/fixtures/hosted-mcp-tools.json`). Check it, build the ZIP to upload, and check that too:

```sh
python3 .github/scripts/check_chatgpt_plugin.py chatgpt
python3 .github/scripts/build_chatgpt_plugin.py chatgpt prized-chatgpt.zip
python3 .github/scripts/check_chatgpt_plugin.py chatgpt --zip prized-chatgpt.zip
```

Upload `prized-chatgpt.zip`, never a ZIP of the folder: the build adds the OAuth settings the portal needs, which the folder must leave out for the desktop app to load the server.

After changing a skill, run the review cases and the prompts it touches through Codex with no window (model tokens only; not part of CI):

```sh
python3 .github/scripts/run_chatgpt_plugin_headless.py review --states running,paused
python3 .github/scripts/run_chatgpt_plugin_headless.py setup routing --states none,running,paused,three
```

## Security

Report a vulnerability to team@prized.dev rather than in a public issue.
