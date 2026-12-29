"""Offline checks. Run with python3 -m unittest discover -s deploy/lightsail."""
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import deploy


class DeploymentChecks(unittest.TestCase):
    def test_archive_includes_app_inputs_and_no_local_credentials(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            for name in deploy.build_files(deploy.ROOT):
                target = root / name
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_text("test")
            allowlist = deploy.DEPLOY / "Dockerfile.dockerignore"
            (root / allowlist).write_bytes((deploy.ROOT / allowlist).read_bytes())
            (root / "frontend/.env.local").write_text(
                "VITE_SUPABASE_URL=https://example.supabase.co\n"
                "VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_demo\n"
                "PRIVATE_KEY=never-upload-this\n"
            )
            for path in ("server-api/.env", "server-api/.env.old-project", "deploy/lightsail/api.env",
                         "deploy/lightsail/demo.pem", "server-ml/data/models/model.pkl", "docs/report.pdf"):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_text("never-upload-this")
            payload = io.BytesIO()
            deploy.package(root, "203.0.113.1", payload)
            with tarfile.open(fileobj=payload) as archive:
                names = archive.getnames()
                self.assertIn("frontend/src/pages/domain-expert/explanations.ts", names)
                self.assertIn("deploy/lightsail/smoke.py", names)
                self.assertIn("deploy/lightsail/compose.direct.yaml", names)
                self.assertIn("server-ml/app/resources/framingham_cvd.csv", names)
                self.assertIn("server-ml/app/resources/tehran_network.json", names)
                self.assertIn("server-ml/app/resources/tehran_people.csv", names)
                self.assertIn("server-ml/app/score_cards/framingham.json", names)
                self.assertIn("server-api/app/data/malaysian_food_swaps.json", names)
                for item in archive:
                    self.assertNotIn(b"never-upload-this", archive.extractfile(item).read())
                self.assertEqual(archive.extractfile("deploy/lightsail/.env").read(), (
                    b"PUBLIC_IP=203.0.113.1\nSUPABASE_URL=https://example.supabase.co\n"
                    b"SUPABASE_PUBLISHABLE_KEY=sb_publishable_demo\n"
                ))

    def test_every_api_config_file_is_deployed(self):
        # The API opens these at runtime; a missing one only fails when a plan is generated.
        config = {path.relative_to(deploy.ROOT) for path in (deploy.ROOT / "server-api/app/config").glob("*.yaml")}
        self.assertTrue(config)
        self.assertEqual(config - set(deploy.build_files(deploy.ROOT)), set())

    def test_every_api_data_file_is_deployed(self):
        # The API opens these when it starts: one missing from the allowlist stops the release.
        app = deploy.ROOT / "server-api/app"
        ignored = app / "knowledge/index"  # built locally, not in Git
        data = {path.relative_to(deploy.ROOT) for folder in ("knowledge", "data") for path in (app / folder).rglob("*.json") if ignored not in path.parents}
        self.assertIn(Path("server-api/app/knowledge/patient_education.json"), data)
        self.assertEqual(data - {Path(name) for name in deploy.build_files(deploy.ROOT)}, set())

    def test_wrong_key_type_is_rejected_before_upload(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "frontend").mkdir()
            (root / "frontend/.env.local").write_text(
                "VITE_SUPABASE_URL=https://example.supabase.co\n"
                "VITE_SUPABASE_PUBLISHABLE_KEY=sb_secret_example\n"
            )
            with self.assertRaisesRegex(ValueError, "publishable key"):
                deploy.public_config(root, "203.0.113.1")

    def test_no_connections_in_dry_run(self):
        with patch.object(deploy.sys, "argv", ["deploy.py", "--dry-run"]), \
             patch.object(deploy, "public_config", return_value=b"offline"), \
             patch.object(deploy.subprocess, "run") as run, patch.object(deploy, "urlopen") as urlopen:
            deploy.main()
            run.assert_not_called()
            urlopen.assert_not_called()

    def test_build_globs_cannot_escape_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / deploy.DEPLOY).mkdir(parents=True)
            for pattern in ("../*.txt", "/tmp/*.txt"):
                (root / deploy.DEPLOY / "Dockerfile.dockerignore").write_text("!" + pattern)
                with self.assertRaisesRegex(ValueError, "inside the checkout"):
                    list(deploy.build_files(root))

    def test_the_server_checks_itself_without_leaving_the_machine(self):
        health = subprocess.CompletedProcess([], 0, b'{"status": "ok", "service": "server-api"}')
        page = subprocess.CompletedProcess([], 0, b'<div id="root"></div><script src="/assets/app.js">')
        for local in (True, False):
            with patch.object(deploy.subprocess, "run", side_effect=[health, page]) as run:
                deploy.verify_https("203.0.113.1", local=local)
            for call in run.call_args_list:
                self.assertEqual("203.0.113.1:443:127.0.0.1:443" in call.args[0], local)


class GitHubReleaseChecks(unittest.TestCase):
    sha = "a" * 40
    run_info = {
        "head_sha": sha, "head_branch": "main", "event": "push",
        "head_repository": {"full_name": deploy.REPOSITORY},
        "path": ".github/workflows/cardioxai.yml", "status": "completed", "conclusion": "success",
    }

    def response(self, runs):
        return io.BytesIO(json.dumps({"workflow_runs": runs}).encode())

    def test_only_a_passing_main_push_for_the_downloaded_commit_can_release(self):
        with patch.object(deploy, "urlopen", return_value=self.response([self.run_info])) as urlopen:
            deploy.check_push_run("main", self.sha)
        request = urlopen.call_args.args[0]
        self.assertIn(f"branch=main&event=push&head_sha={self.sha}&per_page=100", request.full_url)
        self.assertFalse(request.has_header("Authorization"))

    def test_dev_branch_checks_its_own_workflow(self):
        other = {**self.run_info, "path": ".github/workflows/other.yml"}
        dev = {**self.run_info, "head_branch": "dev-wy"}
        with patch.object(deploy, "urlopen", return_value=self.response([other, dev])):
            deploy.check_push_run("dev-wy", self.sha)
        with patch.object(deploy, "urlopen", return_value=self.response([other])), self.assertRaises(RuntimeError):
            deploy.check_push_run("main", self.sha)

    def test_wrong_or_unfinished_runs_fail_closed(self):
        for changes in [
            {"head_sha": "b" * 40}, {"head_branch": "dev-wy"}, {"event": "pull_request"},
            {"event": "workflow_dispatch"},
            {"head_repository": {"full_name": "fork/project"}}, {"head_repository": None},
            {"status": "in_progress"}, {"conclusion": "failure"}, {"conclusion": "cancelled"},
            {"conclusion": "skipped"}, {"conclusion": None},
        ]:
            runs = [{**self.run_info, **changes}, self.run_info]
            with self.subTest(changes=changes), patch.object(deploy, "urlopen", return_value=self.response(runs)):
                with self.assertRaises(RuntimeError):
                    deploy.check_push_run("main", self.sha)

    def test_missing_workflow_or_network_error_cannot_release(self):
        with patch.object(deploy, "urlopen", return_value=self.response([])), self.assertRaises(RuntimeError):
            deploy.check_push_run("main", self.sha)
        for error in (HTTPError("", 404, "Not found", {}, None), URLError("offline")):
            with patch.object(deploy, "urlopen", side_effect=error), self.assertRaises(RuntimeError):
                deploy.check_push_run("main", self.sha)

    def test_failed_ci_cannot_reach_checkout_packaging_or_ssh(self):
        with patch.object(deploy.sys, "argv", ["deploy.py", "1.2.3.4", "--key", "unused", "--github-branch", "main"]), \
             patch.object(deploy.subprocess, "run") as run, \
             patch.object(deploy.subprocess, "check_output", return_value=self.sha), \
             patch.object(deploy, "urlopen", return_value=self.response([])), \
             patch.object(deploy, "package") as package:
            with self.assertRaises(RuntimeError):
                deploy.main()
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][:2], ["git", "clone"])
            package.assert_not_called()

    def test_passed_ci_packages_detached_sources_with_local_public_settings_only(self):
        with patch.object(deploy.sys, "argv", ["deploy.py", "--github-branch", "main", "--dry-run"]), \
             patch.object(deploy.subprocess, "run") as run, \
             patch.object(deploy.subprocess, "check_output", return_value=self.sha), \
             patch.object(deploy, "urlopen", return_value=self.response([self.run_info])), \
             patch.object(deploy, "package") as package:
            deploy.main()
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0][-2:], ["--detach", self.sha])
            self.assertNotEqual(package.call_args.args[0], deploy.ROOT)
            self.assertEqual(package.call_args.kwargs["public_root"], deploy.ROOT)
