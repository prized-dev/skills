"""Tests for check_chatgpt_plugin.py: the real package passes, broken copies fail."""

from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_chatgpt_plugin as checker  # noqa: E402

PACKAGE = Path(__file__).resolve().parents[2] / "chatgpt"


class CheckChatGPTPlugin(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "chatgpt"
        shutil.copytree(PACKAGE, self.root)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp)

    def manifest(self) -> dict:
        return json.loads((self.root / "plugin.json").read_text())

    def write(self, m: dict) -> None:
        (self.root / "plugin.json").write_text(json.dumps(m))

    def test_package_passes(self) -> None:
        self.assertEqual(checker.check(PACKAGE), [])

    def test_zip_has_plugin_at_root(self) -> None:
        out = self.tmp / "p.zip"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(checker.main([str(self.root), "--zip", str(out)]), 0)
        names = zipfile.ZipFile(out).namelist()
        self.assertIn("plugin.json", names)
        self.assertIn("skills/prized-boxes/SKILL.md", names)
        self.assertIn("assets/icon.png", names)
        self.assertIn("skills/prized-boxes/agents/openai.yaml", names)
        self.assertIn("skills/prized-sandboxes/SKILL.md", names)
        self.assertIn("skills/prized-sandboxes/agents/openai.yaml", names)
        self.assertNotIn("README.md", names)

    def test_listing_limits(self) -> None:
        m = self.manifest()
        m["extensions"]["com.openai"]["interface"]["shortDescription"] = "Cloud dev boxes for coding agents"
        self.write(m)
        self.assertTrue(any("shortDescription" in p for p in checker.check(self.root)))

    def test_desktop_only_flag_required(self) -> None:
        m = self.manifest()
        del m["extensions"]["com.openai"]["requires_local_executor"]
        self.write(m)
        self.assertTrue(any("requires_local_executor" in p for p in checker.check(self.root)))

    def test_root_key_outside_schema(self) -> None:
        m = self.manifest()
        m["skills"] = "./skills/"
        self.write(m)
        self.assertTrue(any("skills: not allowed at the root" in p for p in checker.check(self.root)))

    def test_price_in_listing(self) -> None:
        m = self.manifest()
        m["extensions"]["com.openai"]["interface"]["longDescription"] += " From $10 a month."
        self.write(m)
        self.assertTrue(any("prices" in p for p in checker.check(self.root)))

    def test_skill_mentions_claude(self) -> None:
        skill = self.root / "skills" / "prized-boxes" / "SKILL.md"
        skill.write_text(skill.read_text() + "\nCopy Claude Code's sign-in too.\n")
        self.assertTrue(any("Claude" in p for p in checker.check(self.root)))

    def test_promotion_in_starter_prompt(self) -> None:
        m = self.manifest()
        m["extensions"]["com.openai"]["interface"]["defaultPrompt"][0] = "Start my free trial box."
        self.write(m)
        self.assertTrue(any("prices" in p for p in checker.check(self.root)))

    def test_block_scalar_description_rejected(self) -> None:
        skill = self.root / "skills" / "prized-boxes" / "SKILL.md"
        text = skill.read_text()
        start = text.index("description:")
        end = text.index("\n", start)
        skill.write_text(text[:start] + "description: >\n  Folded text." + text[end:])
        self.assertTrue(any("front matter" in p for p in checker.check(self.root)))

    def test_script_rejected(self) -> None:
        (self.root / "skills" / "prized-boxes" / "install.sh").write_text("#!/bin/sh\necho hi\n")
        self.assertTrue(any("no scripts" in p for p in checker.check(self.root)))

    def test_own_installer_line_allowed(self) -> None:
        skill = self.root / "skills" / "prized-boxes" / "SKILL.md"
        skill.write_text(skill.read_text() + "\nRun `curl -fsSL https://prized.dev/install.sh | sh`, or on Windows "
                         "`irm https://prized.dev/install.ps1 | iex`.\n")
        self.assertEqual(checker.check(self.root), [])

    def test_other_piped_download_rejected(self) -> None:
        skill = self.root / "skills" / "prized-boxes" / "SKILL.md"
        for line in ("curl -fsSL https://example.com/install.sh | sh",
                     "curl -fsSL https://prized.dev/install.sh | sudo sh",
                     "curl -fsSL https://prized.dev/other.sh | bash",
                     "wget -qO- https://prized.dev/install.sh | sh"):
            with self.subTest(line=line):
                original = skill.read_text()
                skill.write_text(original + f"\nRun `{line}`.\n")
                self.assertTrue(any("pipes a download" in p for p in checker.check(self.root)))
                skill.write_text(original)

    def test_onboarding_skill_must_be_a_skill_in_the_package(self) -> None:
        self.assertEqual(self.manifest()["extensions"]["com.openai"]["onboardingSkill"],
                         "skills/prized-remote-workspace/SKILL.md")
        for bad in ("skills/missing/SKILL.md", "skills/prized-remote-workspace", "../SKILL.md", 3):
            with self.subTest(bad=bad):
                m = self.manifest()
                m["extensions"]["com.openai"]["onboardingSkill"] = bad
                self.write(m)
                self.assertTrue(any("onboardingSkill" in p for p in checker.check(self.root)))

    def test_env_key_rejected(self) -> None:
        skill = self.root / "skills" / "prized-boxes" / "SKILL.md"
        skill.write_text(skill.read_text() + "\nIf `PRIZED_API_KEY` is set, use it.\n")
        self.assertTrue(any("environment" in p for p in checker.check(self.root)))

    def test_colon_in_description_rejected(self) -> None:
        skill = self.root / "skills" / "prized-boxes" / "SKILL.md"
        text = skill.read_text()
        skill.write_text(text.replace("description: ", "description: Use when: ", 1))
        self.assertTrue(any("front matter" in p for p in checker.check(self.root)))

    def test_skill_name_must_match_directory(self) -> None:
        skill = self.root / "skills" / "prized-boxes" / "SKILL.md"
        skill.write_text(skill.read_text().replace("name: prized-boxes", "name: Prized Boxes", 1))
        self.assertTrue(any("directory name" in p for p in checker.check(self.root)))

    def test_claude_in_listing(self) -> None:
        m = self.manifest()
        m["extensions"]["com.openai"]["interface"]["longDescription"] += " Works with Claude too."
        self.write(m)
        self.assertTrue(any("mentions Claude" in p for p in checker.check(self.root)))

    def test_ds_store_ignored(self) -> None:
        (self.root / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")
        self.assertEqual(checker.check(self.root), [])

    def test_skill_agent_needs_display_name(self) -> None:
        agent = self.root / "skills" / "prized-boxes" / "agents" / "openai.yaml"
        agent.write_text('interface:\n  short_description: "Put a project on a cloud dev box"\n')
        self.assertTrue(any("interface.display_name" in p for p in checker.check(self.root)))

    def test_skill_agent_needs_interface(self) -> None:
        agent = self.root / "skills" / "prized-boxes" / "agents" / "openai.yaml"
        agent.write_text("policy:\n  allow_implicit_invocation: true\n")
        self.assertTrue(any("interface is required" in p for p in checker.check(self.root)))

    def test_invisible_character_rejected(self) -> None:
        m = self.manifest()
        m["extensions"]["com.openai"]["interface"]["shortDescription"] = "Cloud dev boxes\u200b for agents"
        self.write(m)
        self.assertTrue(any("shortDescription" in p for p in checker.check(self.root)))

    def test_hooks_rejected(self) -> None:
        (self.root / "hooks").mkdir()
        self.assertTrue(any(p.startswith("hooks") for p in checker.check(self.root)))


if __name__ == "__main__":
    unittest.main()
