import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "dev"


class DevCliTests(unittest.TestCase):
    def test_dev_script_is_executable_bash(self):
        self.assertTrue(DEV.stat().st_mode & 0o111)
        subprocess.run(["bash", "-n", DEV], check=True)

    def test_check_help_describes_offline_scope(self):
        result = subprocess.run(
            [DEV, "check", "--help"],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertIn("unit tests", result.stdout)
        self.assertIn("does not install", result.stdout)
        self.assertIn("download speech models", result.stdout)

    def test_lock_upgrades_then_exports_with_the_ci_uv_version(self):
        with tempfile.TemporaryDirectory() as directory:
            fake_uvx = Path(directory) / "uvx"
            log = Path(directory) / "calls"
            fake_uvx.write_text(
                '#!/bin/bash\necho "$*" >> "$UVX_LOG"\n', encoding="utf-8"
            )
            fake_uvx.chmod(0o755)
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_UVX_BIN": str(fake_uvx),
                "UVX_LOG": str(log),
            }
            subprocess.run(
                [DEV, "lock", "certifi", "mcp==1.30.0"],
                check=True,
                capture_output=True,
                env=env,
            )
            lock, export = log.read_text(encoding="utf-8").splitlines()

        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        version = lock.split()[0].removeprefix("uv@")
        self.assertIn(f'"uv=={version}"', workflow)
        self.assertEqual(
            lock,
            f"uv@{version} lock --upgrade-package certifi "
            "--upgrade-package mcp==1.30.0",
        )
        self.assertTrue(export.startswith(f"uv@{version} export --locked"))
        self.assertIn("--output-file requirements.lock", export)

    def test_lock_rejects_options(self):
        result = subprocess.run([DEV, "lock", "--upgrade"], capture_output=True)
        self.assertEqual(result.returncode, 2)

    def test_inspector_launches_checkout_server_with_isolated_data(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            fake_npx = temp / "npx"
            fake_npx.write_text(
                "#!/bin/bash\nprintf '%s\\n' \"$@\"\n",
                encoding="utf-8",
            )
            fake_npx.chmod(0o755)
            data_root = temp / "data"
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_NPX_BIN": str(fake_npx),
                "CADENCE_CODE_DEV_DATA_ROOT": str(data_root),
            }

            result = subprocess.run(
                [DEV, "inspector"],
                check=True,
                capture_output=True,
                text=True,
                env=env,
            )

        arguments = result.stdout.splitlines()
        self.assertIn("@modelcontextprotocol/inspector", arguments)
        self.assertIn(
            f"CADENCE_CODE_DATA_DIR={data_root.resolve()}/inspector", arguments
        )
        self.assertIn("CADENCE_CODE_HOST=inspector", arguments)
        self.assertIn(str(ROOT / "bin/cadence-code-mcp-bootstrap"), arguments)

    def test_claude_loads_checkout_directly_with_development_data(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            fake_claude = temp / "claude"
            fake_claude.write_text(
                "#!/bin/bash\n"
                "printf 'cwd=%s\\n' \"$PWD\"\n"
                "printf 'data=%s\\n' \"$CADENCE_CODE_DEV_DATA_DIR\"\n"
                "printf 'arg=%s\\n' \"$@\"\n",
                encoding="utf-8",
            )
            fake_claude.chmod(0o755)
            data_root = temp / "data"
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_CLAUDE_BIN": str(fake_claude),
                "CADENCE_CODE_DEV_DATA_ROOT": str(data_root),
            }

            result = subprocess.run(
                [DEV, "claude", "--model", "test-model"],
                check=False,
                capture_output=True,
                text=True,
                env=env,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"cwd={ROOT}", result.stdout)
        self.assertIn(f"data={data_root.resolve()}/claude", result.stdout)
        self.assertIn("arg=--plugin-dir", result.stdout)
        self.assertIn(f"arg={ROOT}", result.stdout)
        self.assertIn("arg=--model", result.stdout)
        self.assertIn("arg=test-model", result.stdout)

    def test_claude_fresh_resets_onboarding_but_keeps_venv(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            fake_claude = temp / "claude"
            fake_claude.write_text(
                "#!/bin/bash\nprintf 'arg=%s\\n' \"$@\"\n",
                encoding="utf-8",
            )
            fake_claude.chmod(0o755)
            data_root = temp / "data"
            claude_data = data_root / "claude"
            venv = claude_data / "venv"
            venv.mkdir(parents=True)
            (claude_data / "config.toml").write_text("configured\n")
            (claude_data / "onboarding-v1.complete").write_text("done\n")
            keep = venv / "keep"
            keep.write_text("warm\n")
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_CLAUDE_BIN": str(fake_claude),
                "CADENCE_CODE_DEV_DATA_ROOT": str(data_root),
            }

            result = subprocess.run(
                [DEV, "claude", "--fresh"],
                check=False,
                capture_output=True,
                text=True,
                env=env,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((claude_data / "config.toml").exists())
            self.assertFalse((claude_data / "onboarding-v1.complete").exists())
            self.assertTrue(keep.exists())
        self.assertNotIn("arg=--fresh", result.stdout)

    def test_codex_injects_checkout_mcp_without_marketplace(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            fake_codex = temp / "codex"
            fake_codex.write_text(
                "#!/bin/bash\n"
                "printf 'cwd=%s\\n' \"$PWD\"\n"
                "printf 'arg=%s\\n' \"$@\"\n",
                encoding="utf-8",
            )
            fake_codex.chmod(0o755)
            data_root = temp / "data"
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_CODEX_BIN": str(fake_codex),
                "CADENCE_CODE_DEV_DATA_ROOT": str(data_root),
            }

            result = subprocess.run(
                [DEV, "codex", "--model", "test-model"],
                check=True,
                capture_output=True,
                text=True,
                env=env,
            )

        arguments = result.stdout.splitlines()
        self.assertIn(f"cwd={ROOT}", arguments)
        self.assertIn("arg=-C", arguments)
        self.assertIn(f"arg={ROOT}", arguments)
        self.assertIn(
            "arg=mcp_servers.cadence-code.command="
            f"{ROOT}/bin/cadence-code-mcp-bootstrap",
            arguments,
        )
        self.assertIn(
            "arg=mcp_servers.cadence-code.env.CADENCE_CODE_DATA_DIR="
            f"{data_root.resolve()}/codex",
            arguments,
        )
        self.assertIn(
            "arg=mcp_servers.cadence-code.env.CADENCE_CODE_HOST=codex",
            arguments,
        )
        self.assertIn("arg=mcp_servers.cadence-code.required=true", arguments)
        self.assertNotIn("plugin", " ".join(arguments))
        self.assertNotIn("marketplace", " ".join(arguments))

    def test_codex_development_skills_point_at_all_canonical_sources(self):
        canonical_root = ROOT / "skills"
        development_root = ROOT / ".agents/skills"
        canonical_skills = {
            path.name for path in canonical_root.iterdir() if path.is_dir()
        }
        development_skills = {path.name for path in development_root.iterdir()}

        self.assertEqual(development_skills, canonical_skills)
        for name in canonical_skills:
            development_skill = development_root / name
            self.assertTrue(development_skill.is_symlink())
            self.assertEqual(
                development_skill.readlink(), Path("../../skills") / name
            )
            self.assertEqual(development_skill.resolve(), canonical_root / name)

    def test_codex_fresh_resets_onboarding_but_keeps_venv(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            fake_codex = temp / "codex"
            fake_codex.write_text(
                "#!/bin/bash\nprintf 'arg=%s\\n' \"$@\"\n",
                encoding="utf-8",
            )
            fake_codex.chmod(0o755)
            data_root = temp / "data"
            codex_data = data_root / "codex"
            venv = codex_data / "venv"
            venv.mkdir(parents=True)
            (codex_data / "config.toml").write_text("configured\n")
            (codex_data / "onboarding-v1.complete").write_text("done\n")
            keep = venv / "keep"
            keep.write_text("warm\n")
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_CODEX_BIN": str(fake_codex),
                "CADENCE_CODE_DEV_DATA_ROOT": str(data_root),
            }

            result = subprocess.run(
                [DEV, "codex", "--fresh"],
                check=False,
                capture_output=True,
                text=True,
                env=env,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((codex_data / "config.toml").exists())
            self.assertFalse((codex_data / "onboarding-v1.complete").exists())
            self.assertTrue(keep.exists())
        self.assertNotIn("arg=--fresh", result.stdout)

    def test_agy_loads_checkout_with_development_data(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            fake_agy = temp / "agy"
            fake_agy.write_text(
                "#!/bin/bash\n"
                "printf 'cwd=%s\\n' \"$PWD\"\n"
                "printf 'data=%s\\n' \"$CADENCE_CODE_DATA_DIR\"\n"
                "printf 'host=%s\\n' \"$CADENCE_CODE_HOST\"\n"
                "printf 'arg=%s\\n' \"$@\"\n",
                encoding="utf-8",
            )
            fake_agy.chmod(0o755)
            data_root = temp / "data"
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_AGY_BIN": str(fake_agy),
                "CADENCE_CODE_DEV_DATA_ROOT": str(data_root),
            }

            result = subprocess.run(
                [DEV, "agy", "--no-install", "--model", "test-model"],
                check=True,
                capture_output=True,
                text=True,
                env=env,
            )

        self.assertIn(f"cwd={ROOT}", result.stdout)
        self.assertIn(f"data={data_root.resolve()}/antigravity", result.stdout)
        self.assertIn("host=antigravity", result.stdout)
        self.assertIn("arg=--model", result.stdout)
        self.assertIn("arg=test-model", result.stdout)
        self.assertNotIn("arg=--no-install", result.stdout)

    def test_agy_installs_a_staged_copy_because_workspace_config_is_ignored(self):
        """AGY 1.1.6 ignores workspace MCP configuration, so ./dev agy installs.

        Verified against the real CLI: a session in the checkout reports no
        voice_ tools until `agy plugin install` runs, and the installer copies
        its argument verbatim -- development venvs included, and a stale
        symlink in them aborts the copy. The launcher must therefore install a
        staging copy holding only tracked and non-ignored files.
        """
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            fake_agy = temp / "agy"
            # On install, record what the staged tree contains while it still
            # exists; the launcher removes it after the call.
            fake_agy.write_text(
                "#!/bin/bash\n"
                f"calls={temp / 'calls'}\n"
                'printf \'call=%s\\n\' "$*" >>"$calls"\n'
                'if [ "${1:-}" = plugin ] && [ "${2:-}" = install ]; then\n'
                '  staged="$3"\n'
                '  [ "$staged" != "' + str(ROOT) + '" ] || '
                "echo staged=checkout-itself >>\"$calls\"\n"
                '  [ -f "$staged/plugin.json" ] && '
                "echo staged=plugin-json >>\"$calls\"\n"
                '  [ -x "$staged/bin/cadence-code-mcp-bootstrap" ] && '
                "echo staged=bootstrap-executable >>\"$calls\"\n"
                '  [ -e "$staged/.git" ] || echo staged=no-git >>"$calls"\n'
                '  [ -e "$staged/.cadence-code-dev" ] || '
                "echo staged=no-dev-state >>\"$calls\"\n"
                "fi\n"
                "exit 0\n",
                encoding="utf-8",
            )
            fake_agy.chmod(0o755)
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_AGY_BIN": str(fake_agy),
                "CADENCE_CODE_DEV_DATA_ROOT": str(temp / "data"),
            }

            subprocess.run(
                [DEV, "agy"], check=True, capture_output=True, text=True, env=env
            )
            calls = (temp / "calls").read_text(encoding="utf-8")
            self.assertIn("call=plugin uninstall cadence-code", calls)
            self.assertIn("call=plugin install ", calls)
            self.assertNotIn("staged=checkout-itself", calls)
            self.assertIn("staged=plugin-json", calls)
            self.assertIn("staged=bootstrap-executable", calls)
            self.assertIn("staged=no-git", calls)
            self.assertIn("staged=no-dev-state", calls)

            (temp / "calls").unlink()
            subprocess.run(
                [DEV, "agy", "--no-install"],
                check=True,
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertNotIn("plugin install", (temp / "calls").read_text())

    def test_agy_fresh_resets_onboarding_but_keeps_venv(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            fake_agy = temp / "agy"
            fake_agy.write_text(
                "#!/bin/bash\nprintf 'arg=%s\\n' \"$@\"\n",
                encoding="utf-8",
            )
            fake_agy.chmod(0o755)
            data_root = temp / "data"
            agy_data = data_root / "antigravity"
            venv = agy_data / "venv"
            venv.mkdir(parents=True)
            (agy_data / "config.toml").write_text("configured\n")
            (agy_data / "onboarding-v1.complete").write_text("done\n")
            keep = venv / "keep"
            keep.write_text("warm\n")
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_AGY_BIN": str(fake_agy),
                "CADENCE_CODE_DEV_DATA_ROOT": str(data_root),
            }

            result = subprocess.run(
                [DEV, "agy", "--fresh", "--no-install"],
                check=False,
                capture_output=True,
                text=True,
                env=env,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((agy_data / "config.toml").exists())
            self.assertFalse((agy_data / "onboarding-v1.complete").exists())
            self.assertTrue(keep.exists())
        self.assertNotIn("arg=--fresh", result.stdout)

    def test_reset_removes_only_guarded_development_root(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            data_root = temp / ".cadence-code-dev"
            (data_root / "codex/venv").mkdir(parents=True)
            (data_root / "codex/config.toml").write_text("configured\n")
            fake_pgrep = temp / "pgrep"
            fake_pgrep.write_text("#!/bin/bash\nexit 1\n", encoding="utf-8")
            fake_pgrep.chmod(0o755)
            fake_trash = temp / "trash"
            fake_trash.write_text(
                "#!/bin/bash\nrm -rf -- \"$1\"\n",
                encoding="utf-8",
            )
            fake_trash.chmod(0o755)
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_DATA_ROOT": str(data_root),
                "CADENCE_CODE_DEV_PGREP_BIN": str(fake_pgrep),
                "CADENCE_CODE_DEV_TRASH_BIN": str(fake_trash),
            }

            result = subprocess.run(
                [DEV, "reset"],
                check=False,
                capture_output=True,
                text=True,
                env=env,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(data_root.exists())
        self.assertIn("to Trash", result.stdout)

    def test_reset_refuses_while_cadence_code_process_is_running(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            data_root = temp / ".cadence-code-dev"
            data_root.mkdir()
            fake_pgrep = temp / "pgrep"
            fake_pgrep.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
            fake_pgrep.chmod(0o755)
            env = {
                **os.environ,
                "CADENCE_CODE_DEV_DATA_ROOT": str(data_root),
                "CADENCE_CODE_DEV_PGREP_BIN": str(fake_pgrep),
            }

            result = subprocess.run(
                [DEV, "reset"],
                check=False,
                capture_output=True,
                text=True,
                env=env,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(data_root.exists())
        self.assertIn("stop every Cadence Code host session", result.stderr)


if __name__ == "__main__":
    unittest.main()
