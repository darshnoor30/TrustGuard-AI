import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import host_check as host
import launch_local


class HostChecks(unittest.TestCase):
    def test_full_defaults_match_recorded_model(self):
        import json
        path = Path(__file__).parent / "evidence" / "qwen-live.json"
        run = json.loads(path.read_text(encoding="utf8"))["integration"]
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(host.model_env(), {
                "TG_MODEL": run["model_probe"]["model"],
                "TG_DIGEST": run["model_probe"]["digest"],
                "TG_OLLAMA_TAG": run["ollama_version"],
            })
            self.assertNotIn("TG_MODEL", os.environ)

    def test_partial_profile_never_inherits_pins(self):
        profile = dict(TG_MODEL="example:1", TG_DIGEST="f"*64, TG_OLLAMA_TAG="1.2.3")
        with patch.dict(os.environ, profile, clear=True):
            self.assertEqual(host.model_env(), profile)
        for name in profile:
            with patch.dict(os.environ, {name: profile[name]}, clear=True):
                with self.assertRaises(ValueError):
                    host.model_env()

    def test_model_observation_survives_workflow_failure(self):
        import json

        def fail(full, details):
            details.update(
                postgresql_ready=True, model_probe={"valid_plans": 4, "matched": 1}
            )
            raise RuntimeError("Context conflict")

        with (
            patch("host_check.status", return_value="ok"),
            patch("host_check.exercise", side_effect=fail),
            patch("launch_local.launch"),
            patch("host_check.local", return_value={}),
            patch("host_check.outage", return_value={}),
            patch("provider.request", side_effect=OSError),
            patch.dict(os.environ, TG_SAVE_CHECK="0"),
            patch("builtins.print") as output,
        ):
            self.assertEqual(host.run(True, True), 2)
        report = json.loads(output.call_args.args[0])
        self.assertEqual(report["live_workflow"], "failed")
        self.assertEqual(report["postgresql"], "ready")
        self.assertEqual(report["inference"], "observed")

    def test_restart_reconnects_before_sending_token(self):
        # Real HTTP transport, simulated Docker mappings and fixture responses.
        from fastapi import FastAPI, Request
        from network_check import serve

        first, second = FastAPI(), FastAPI()
        seen = []

        @first.get("/ready")
        @second.get("/ready")
        def ready():
            return {"ready": True}

        @first.get("/health")
        @second.get("/health")
        def health():
            return {"auth": "signed", "storage": "postgresql"}

        @second.get("/tickets")
        def tickets():
            return [{"category": "support"}]

        @second.get("/audit")
        def audit():
            return {"chain_valid": True}

        async def record(request: Request, call_next):
            seen.append(
                (
                    request.url.port,
                    request.url.path,
                    request.headers.get("authorization"),
                )
            )
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            return response

        for app in (first, second):
            app.middleware("http")(record)
        with serve(first) as old, serve(second) as new:
            ports = iter([old, new])

            def docker(args, **kwargs):
                data = f"127.0.0.1:{next(ports)}".encode() if "port" in args else b""
                return subprocess.CompletedProcess(args, 0, data, b"")

            details = {}
            with (
                patch("host_check.subprocess.run", side_effect=docker),
                patch("host_check.scenario", return_value=("test-grant", {})),
            ):
                result = host.exercise(details=details)
            self.assertTrue(result["gateway_restart"])
            self.assertTrue(details["port_changed"])
            self.assertEqual(
                seen,
                [
                    (old, "/ready", None),
                    (old, "/health", None),
                    (new, "/ready", None),
                    (new, "/health", None),
                    (new, "/tickets", "Bearer test-grant"),
                    (new, "/audit", "Bearer test-grant"),
                ],
            )

    def test_failure_report_before_cleanup(self):
        def docker(args, **kwargs):
            data = (
                b"127.0.0.1:12345"
                if "port" in args
                else b'File "/app/service.py", line 81, password=SECRET OperationalError'
            )
            return subprocess.CompletedProcess(args, 0, data, b"")

        details = {}
        with (
            patch("host_check.subprocess.run", side_effect=docker) as run,
            patch("host_check.client") as client,
            patch("host_check.time.sleep"),
            self.assertRaises(RuntimeError),
        ):
            client.return_value.side_effect = RuntimeError(
                "/ready: expected 200, got 503"
            )
            host.exercise(details=details)
        self.assertEqual(details["phase"], "gateway readiness")
        self.assertIn("503", details["check"])
        self.assertEqual(details["gateway"]["frames"], ["service.py:81"])
        self.assertNotIn("SECRET", str(details))
        self.assertIn("down", run.call_args.args[0])

    def test_denied_pipe_does_not_restart_docker(self):
        result = subprocess.CompletedProcess(
            [],
            1,
            b"",
            b"permission denied while trying to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine",
        )
        with (
            patch("host_check.subprocess.run", return_value=result) as commands,
            patch("host_check.exercise") as stack,
            patch("launch_local.launch"),
            patch("host_check.local", return_value={}),
            patch("host_check.outage", return_value={}),
            patch("provider.request", side_effect=OSError()),
            patch.dict(os.environ, TG_SAVE_CHECK="0"),
            patch("builtins.print"),
        ):
            self.assertEqual(host.status("docker", "info"), "access denied")
            self.assertEqual(host.run(True, True), 2)
            self.assertFalse(any("start" in c.args[0] for c in commands.call_args_list))
            stack.assert_not_called()

    def test_child_http_and_occupied_port(self):
        with patch("webbrowser.open_new_tab") as browser:
            launch_local.launch(True)
            browser.assert_not_called()

    def test_windows_denial(self):
        result = subprocess.CompletedProcess(
            [], 1, b"W\x00s\x00l\x00/\x00" + "E_ACCESSDENIED".encode("utf-16-le"), b""
        )
        with patch("host_check.subprocess.run", return_value=result):
            self.assertEqual(host.status("wsl.exe"), "access denied")

    def test_missing_engine_never_launches_stack(self):
        with (
            patch("host_check.status", return_value="missing"),
            patch("host_check.exercise") as stack,
            patch("launch_local.launch"),
            patch("host_check.local", return_value={}),
            patch("host_check.outage", return_value={}),
            patch("provider.request", return_value={"models": [{}]}),
            patch.dict(os.environ, TRUSTGUARD_OLLAMA_MODEL=""),
            patch("builtins.print"),
        ):
            self.assertEqual(host.run(True, True), 2)
            self.assertEqual(host.run(), 2)
            stack.assert_not_called()

    def test_reject_unsafe_model_settings_before_build(self):
        for model, digest, version in [
            ("example:cloud", "f" * 64, "1.2.3"),
            ("example:1", "", "1.2.3"),
            ("example:1", "f" * 64, "latest"),
        ]:
            with (
                patch.dict(
                    os.environ, TG_MODEL=model, TG_DIGEST=digest, TG_OLLAMA_TAG=version
                ),
                patch("host_check.subprocess.run") as run,
                self.assertRaises(ValueError),
            ):
                try:
                    host.exercise(True)
                finally:
                    run.assert_not_called()

    def test_fresh_build_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            host.prepare(root, True)
            self.assertTrue((root / "intent_encoder.npz").exists())
            self.assertTrue((root / "secrets/issuer.pem").exists())
            self.assertFalse((root / ".env").exists())
            self.assertFalse((root / "trustguard.db").exists())
            self.assertNotIn("!secrets", (root / ".dockerignore").read_text())

    def test_build_failure_cleans_only_own_project(self):
        def command(args, **kwargs):
            if "up" in args:
                raise subprocess.CalledProcessError(1, args)
            return subprocess.CompletedProcess(args, 0, b"", b"")

        with (
            patch("host_check.subprocess.run", side_effect=command) as run,
            self.assertRaises(subprocess.CalledProcessError),
        ):
            host.exercise()
        commands = [c.args[0] for c in run.call_args_list]
        self.assertEqual(len(commands), 3)
        self.assertTrue(all(c[:8] == commands[0][:8] for c in commands))
        self.assertRegex(commands[0][5], "^tgcheck[a-f0-9]{16}$")
        self.assertIn("down", commands[-1])
        self.assertIn("--volumes", commands[-1])
