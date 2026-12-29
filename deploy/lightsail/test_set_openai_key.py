"""Offline checks. The server part runs in a temporary home folder with stand-ins for sudo and flock."""
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import set_openai_key


KEY = "sk-proj-" + "a1B2_-" * 8


class ServerPart(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / "cardioxai/current").mkdir(parents=True)
        self.env = self.home / "cardioxai/api.env"
        self.command("sudo", 'echo "$@" >> "$HOME/calls"; cat > /dev/null')
        self.command("flock", "exit 0")

    def command(self, name, body):
        path = self.home / "bin" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)

    def install(self):
        return subprocess.run(["bash", "-c", set_openai_key.INSTALL], input=KEY + "\n", text=True, capture_output=True,
                              env={"HOME": str(self.home), "PATH": f"{self.home / 'bin'}:{os.environ['PATH']}"})

    def test_only_the_key_line_changes(self):
        # No line break at the end, as an editor may leave it.
        self.env.write_text("DATABASE_URL=postgresql://u:p%23@host/db\nOPENAI_API_KEY=old\nAI_LIMIT_PER_DAY=9")
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.env.read_text(),
                         f"DATABASE_URL=postgresql://u:p%23@host/db\nAI_LIMIT_PER_DAY=9\nOPENAI_API_KEY={KEY}\n")

    def test_the_file_stays_private_and_no_copy_is_left(self):
        self.install()
        self.assertEqual(self.env.stat().st_mode & 0o777, 0o600)
        self.assertEqual(sorted(p.name for p in self.env.parent.iterdir()), ["api.env", "current", "release.lock"])

    def test_the_api_restarts_and_the_key_is_never_shown(self):
        result = self.install()
        calls = (self.home / "calls").read_text()
        self.assertIn("docker compose up -d --force-recreate --wait api", calls)
        self.assertNotIn(KEY, calls + result.stdout + result.stderr)

    def test_nothing_changes_during_a_release(self):
        self.env.write_text("DATABASE_URL=x\n")
        self.command("flock", "exit 1")
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("release is running", result.stderr)
        self.assertEqual(self.env.read_text(), "DATABASE_URL=x\n")


class MacPart(unittest.TestCase):
    def run_main(self, typed, returncode=0):
        with tempfile.NamedTemporaryFile() as pem, \
                patch("sys.argv", ["set_openai_key.py", "8.8.8.8", "--key", pem.name]), \
                patch("set_openai_key.getpass", return_value=typed), \
                patch("subprocess.run", return_value=subprocess.CompletedProcess([], returncode)) as ssh:
            with redirect_stdout(io.StringIO()) as shown:
                set_openai_key.main()
        return ssh, shown.getvalue()

    def test_the_key_travels_on_standard_input_only(self):
        ssh, shown = self.run_main(f"  {KEY} \n")
        self.assertEqual(ssh.call_args.kwargs["input"], f"{KEY}\n")
        self.assertNotIn(KEY, " ".join(ssh.call_args.args[0]) + shown)

    def test_a_wrong_paste_is_refused_without_repeating_it(self):
        for typed in ("", "hello", f"OPENAI_API_KEY={KEY}", f"{KEY}\nDATABASE_URL=x"):
            with self.subTest(typed=typed), self.assertRaises(ValueError) as refused:
                self.run_main(typed)
            self.assertNotIn(KEY, str(refused.exception))


if __name__ == "__main__":
    unittest.main()
