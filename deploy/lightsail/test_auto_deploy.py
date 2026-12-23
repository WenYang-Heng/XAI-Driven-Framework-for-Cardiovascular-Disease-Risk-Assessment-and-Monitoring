"""Rehearse automatic releases with a local Git remote. Real Docker is used only when CI asks for it."""
import fcntl
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import auto_deploy
import deploy

# Stands in for `sudo -n docker ...`: answers the two questions the script asks and records every call.
FAKE_SUDO = """#!/bin/sh
echo "$(pwd -P)|$*" >> "$CALLS"
case "$*" in
  "-n docker compose ps -q $STOPPED") ;;
  "-n docker compose ps -q "*) echo "container-$6" ;;
  "-n docker inspect "*) for last; do :; done; echo "sha256:$(cat "$HOME/running" 2>/dev/null || echo old)-${last#container-}" ;;
  "-n docker compose up "*) [ -z "$UNDO_FAILS" ] ;;
esac
"""
FAKE_SETUP = """set -eu
test "$CARDIOXAI_RELEASE_LOCKED" = 1
echo "$PWD" >> "$SETUPS"
%s
ln -sfn "$PWD" "$HOME/cardioxai/current"
"""


class AutomaticReleases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.base = self.home / "cardioxai"
        self.old = self.base / "release.old/deploy/lightsail"
        self.old.mkdir(parents=True)
        self.settings = "PUBLIC_IP=203.0.113.1\nSUPABASE_URL=https://example.supabase.co\n"
        (self.old / ".env").write_text(self.settings)
        (self.base / "current").symlink_to(self.old)
        self.remote = self.home / "remote"
        self.git("init", "-q", "-b", "main", str(self.remote), cwd=self.home)
        tools = self.home / "bin"
        tools.mkdir()
        (tools / "sudo").write_text(FAKE_SUDO)
        (tools / "sudo").chmod(0o755)
        self.calls, self.setups = self.home / "calls", self.home / "setups"
        env = {"HOME": str(self.home), "PATH": f"{tools}:{os.environ['PATH']}", "CALLS": str(self.calls),
               "SETUPS": str(self.setups), "STOPPED": "none", "UNDO_FAILS": ""}
        for patcher in (patch.dict(os.environ, env), patch.object(auto_deploy, "BASE", self.base),
                        patch.object(auto_deploy, "REMOTE", self.remote.as_uri())):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.ci = self.start(patch.object(deploy, "check_push_run"))
        self.https = self.start(patch.object(deploy, "verify_https"))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def git(self, *arguments, cwd=None):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *arguments],
                                       cwd=cwd or self.remote, text=True).strip()

    def push(self, setup=":"):
        folder = self.remote / "deploy/lightsail"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "setup.sh").write_text(FAKE_SETUP % setup)
        self.git("add", ".")
        self.git("commit", "-q", "--allow-empty", "-m", "release")
        return self.git("rev-parse", "HEAD")

    def update(self, **options):
        output = io.StringIO()
        with redirect_stdout(output):
            auto_deploy.update(**options)
        return output.getvalue()

    def docker_calls(self, text):
        lines = self.calls.read_text().splitlines() if self.calls.exists() else []
        return [line for line in lines if text in line]

    def releases(self):
        return len(self.setups.read_text().splitlines()) if self.setups.exists() else 0

    def state(self):
        path = self.base / "auto-deploy.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def assert_untouched(self):
        self.assertEqual((self.base / "current").resolve(), self.old)
        self.assertEqual(self.releases(), 0)
        self.assertEqual(self.docker_calls("docker tag") + self.docker_calls("compose up"), [])
        self.assertEqual([path.name for path in self.base.glob("release.*") if path.is_dir()], ["release.old"])
        self.assertEqual(self.state(), {})

    def test_a_tested_commit_goes_live_once(self):
        sha = self.push()
        self.update()
        live = (self.base / "current").resolve()
        self.assertNotEqual(live, self.old)
        self.assertEqual((live / ".env").read_text(), self.settings)
        self.assertEqual((live / ".env").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.state(), {"live": sha})
        self.ci.assert_called_with("main", sha)
        for service in ("web", "api", "ml"):
            self.assertTrue(self.docker_calls(f"docker tag sha256:old-{service} cardioxai-{service}:previous"))
        self.assertEqual(self.docker_calls(":latest"), [])
        self.assertEqual(self.update(), "")
        self.assertEqual(self.releases(), 1)

    def test_untested_code_never_goes_live(self):
        self.push()
        self.ci.side_effect = RuntimeError("CI has not passed")
        self.assertIn("CI has not passed", self.update())
        self.assert_untouched()

    def test_a_failed_release_is_undone_and_not_repeated(self):
        sha = self.push(setup='ln -sfn "$PWD" "$HOME/cardioxai/current"; exit 1')
        with self.assertRaisesRegex(RuntimeError, "previous version is back"):
            self.update()
        self.assertEqual((self.base / "current").resolve(), self.old)
        for service in ("web", "api", "ml"):
            self.assertTrue(self.docker_calls(f"docker tag sha256:old-{service} cardioxai-{service}:latest"))
        self.assertTrue(self.docker_calls("compose up")[0].startswith(f"{self.old}|"))
        self.assertEqual(self.state(), {"failed": sha})
        self.assertEqual(self.update(), "")
        self.assertEqual(self.releases(), 1)
        with self.assertRaises(RuntimeError):
            self.update(retry=True)
        self.assertEqual(self.releases(), 2)

    def test_a_new_commit_is_tried_after_a_failed_one(self):
        self.push(setup="exit 1")
        with self.assertRaises(RuntimeError):
            self.update()
        sha = self.push()
        self.update()
        self.assertEqual(self.state(), {"live": sha})

    def test_a_site_that_stops_answering_is_undone(self):
        self.push()
        self.https.side_effect = [None, RuntimeError("HTTPS is not ready"), None]
        with self.assertRaisesRegex(RuntimeError, "previous version is back"):
            self.update()
        self.assertEqual((self.base / "current").resolve(), self.old)

    def test_a_failed_undo_asks_for_help(self):
        self.push(setup="exit 1")
        with patch.dict(os.environ, {"UNDO_FAILS": "1"}), self.assertRaisesRegex(RuntimeError, "could not be restored"):
            self.update()

    def test_an_undo_that_leaves_the_new_version_running_asks_for_help(self):
        self.push(setup='echo new > "$HOME/running"; exit 1')
        with self.assertRaisesRegex(RuntimeError, "could not be restored"):
            self.update()

    def test_an_unhealthy_site_is_left_for_a_person(self):
        self.push()
        self.https.side_effect = RuntimeError("HTTPS is not ready")
        with self.assertRaises(RuntimeError):
            self.update()
        self.assert_untouched()
        self.https.side_effect = None
        with patch.dict(os.environ, {"STOPPED": "api"}), self.assertRaisesRegex(RuntimeError, "api is not running"):
            self.update()
        self.assert_untouched()

    def test_only_the_commit_that_was_checked_is_used(self):
        self.push()
        self.ci.side_effect = lambda *_: self.push()
        with self.assertRaisesRegex(RuntimeError, "changed during the download"):
            self.update()
        self.assert_untouched()

    def test_two_releases_cannot_overlap(self):
        self.push()
        with (self.base / "release.lock").open("w") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.assertIn("Another release is running", self.update())
        self.assert_untouched()

    def test_dry_run_changes_nothing(self):
        sha = self.push()
        self.assertIn(sha[:12], self.update(dry_run=True))
        self.assert_untouched()

    @unittest.skipUnless(shutil.which("flock"), "setup.sh only runs on Ubuntu")
    def test_a_manual_release_waits_for_an_automatic_one(self):
        with (self.base / "release.lock").open("w") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            result = subprocess.run(["bash", str(Path(__file__).with_name("setup.sh"))], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Another release is running", result.stderr)


# Never run this on the live server: it uses the same image names.
@unittest.skipUnless(os.environ.get("CARDIOXAI_DOCKER_TEST") == "1", "needs a disposable machine with Docker")
class UndoWithRealDocker(unittest.TestCase):
    def test_undo_brings_the_old_containers_back(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(auto_deploy, "BASE", Path(temp).resolve()), \
             patch.object(deploy, "verify_https"):
            folders = []
            for version in ("old", "new"):
                folder = auto_deploy.BASE / version
                folder.mkdir()
                folders.append(folder)
                (folder / "Dockerfile").write_text(
                    f"FROM busybox:1.37\nRUN echo {version} > /version\nCMD [\"sleep\", \"600\"]\n")
                services = {name: {"build": ".", "init": True} for name in auto_deploy.SERVICES}
                (folder / "compose.yaml").write_text(json.dumps({"name": "cardioxai", "services": services}))
            old, new = folders
            self.addCleanup(subprocess.run, ["sudo", "docker", "rm", "-f", *(
                f"cardioxai-{name}-1" for name in auto_deploy.SERVICES)], capture_output=True)

            def start(folder):
                # Same two steps as setup.sh. With `up --build`, Compose 2.38 labels the new containers with the old
                # image, so the undo would see nothing to replace.
                for step in (["build"], ["up", "-d", "--no-build", "--wait"]):
                    subprocess.run(["sudo", "docker", "compose", *step], cwd=folder, check=True)

            def versions(folder):
                return {subprocess.check_output(["sudo", "docker", "compose", "exec", "-T", name, "cat", "/version"],
                                                cwd=folder, text=True).strip() for name in auto_deploy.SERVICES}

            start(old)
            images = auto_deploy.running_images(old)
            start(new)
            self.assertEqual(versions(new), {"new"})
            auto_deploy.undo(old, images, "203.0.113.1")
            self.assertEqual(versions(old), {"old"})
            self.assertEqual((auto_deploy.BASE / "current").resolve(), old)


if __name__ == "__main__":
    unittest.main()
