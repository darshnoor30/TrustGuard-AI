"""Local development diagnostics and disposable Docker integration exercise."""

import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time

from lab_identity import provision
from network_check import client, scenario, verify, local, outage
import provider


def status(*args, timeout=12):
    try:
        r = subprocess.run(args, capture_output=True, timeout=timeout)
    except FileNotFoundError:
        return "missing"
    except subprocess.TimeoutExpired:
        return "timeout"
    except PermissionError:
        return "access denied"
    except OSError:
        return "unavailable"
    if r.returncode == 0:
        return "ok"
    data = (r.stdout + r.stderr).replace(b"\x00", b"").lower()
    if any(
        msg in data
        for msg in (
            b"accessdenied",
            b"access is denied",
            b"permission denied",
            b"access denied",
        )
    ):
        return "access denied"
    if b"dockerdesktoplinuxengine" in data:
        return "engine unreachable"
    return "failed"


def model_env():
    patterns = {
        "TG_MODEL": r"[a-z0-9][a-z0-9_.-]{0,70}:[a-z0-9][a-z0-9_.-]{0,40}",
        "TG_DIGEST": r"[a-f0-9]{64}",
        "TG_OLLAMA_TAG": r"[0-9]+\.[0-9]+\.[0-9]+",
    }
    values = {key: os.getenv(key, "") for key in patterns}
    # Local --full rehearsal only. Never combine an override with unrelated pins.
    if not any(key in os.environ for key in patterns):
        values = {
            "TG_MODEL": "qwen2.5:1.5b",
            "TG_DIGEST": "65ec06548149b04c096a120e4a6da9d4017ea809c91734ea5631e89f96ddc57b",
            "TG_OLLAMA_TAG": "0.40.25",
        }
        print("Using recorded Qwen2.5 1.5B and Ollama 0.40.25 for this temporary check.", flush=True)
    for key, value in values.items():
        if not re.fullmatch(patterns[key], value) or "cloud" in value:
            raise ValueError(key)
    return values


def prepare(folder, full):
    source = Path(__file__).resolve().parent
    for name in ["Dockerfile", ".dockerignore", "compose.yaml", "bootstrap.sql"] + (
        ["compose.ollama.yaml"] if full else []
    ):
        shutil.copyfile(source / name, folder / name)
    for line in (source / ".dockerignore").read_text().splitlines():
        if re.fullmatch(r"![\w.\-]+", line):
            shutil.copyfile(source / line[1:], folder / line[1:])
    for path in source.glob("requirements*.txt"):
        shutil.copyfile(path, folder / path.name)
    shutil.copytree(source / "dashboard", folder / "dashboard")
    provision(folder / "secrets")


def signals(log):
    # Never persist raw Docker logs or connection strings.
    labels = [
        "permission denied",
        "password authentication failed",
        "connection refused",
        "read-only file system",
        "no space left",
        "out of memory",
        "no such file",
        "does not exist",
        "could not translate host",
        "syntax error",
        "ModuleNotFoundError",
        "ImportError",
        "ValueError",
        "TypeError",
        "RuntimeError",
        "OperationalError",
        "IntegrityError",
        "ProgrammingError",
        "InsufficientPrivilege",
        "UndefinedTable",
        "InvalidPassword",
        "NotNullViolation",
        "UndefinedColumn",
        "UniqueViolation",
        "OpenBLAS",
        "can't start new thread",
    ]
    frames = re.findall(r'File "/app/([a-z_]+\.py)", line (\d+)', log)
    return {
        "signals": [s for s in labels if s.lower() in log.lower()],
        "frames": [f"{f}:{n}" for f, n in frames[-5:]],
    }


def exercise(full=False, config_only=False, details=None):
    details = {} if details is None else details
    options = model_env() if full else {}
    project = "tgcheck" + secrets.token_hex(8)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        prepare(folder, full)
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("COMPOSE_", "DOCKER_", "TG_"))
        }
        env.update(options, TG_PORT="0")
        base = [
            "docker",
            "--context",
            "desktop-linux",
            "compose",
            "-p",
            project,
            "-f",
            "compose.yaml",
        ]
        if full:
            base.extend(["-f", "compose.ollama.yaml"])

        def command(*args, timeout=90):
            return (
                subprocess.run(
                    [*base, *args],
                    cwd=folder,
                    env=env,
                    timeout=timeout,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=True,
                )
                .stdout.decode()
                .strip()
            )

        command("config", "--quiet")
        if config_only:
            return "ok"
        print("Starting disposable Docker project", project, flush=True)
        try:
            print(
                "Building the gateway and starting PostgreSQL. This step can take up to 15 minutes.",
                flush=True,
            )
            command("up", "--build", "-d", timeout=900)
            print("Compose startup completed. Checking services.", flush=True)
            if full:
                details["phase"] = "Ollama startup"
                details["ollama_version"] = options["TG_OLLAMA_TAG"]
                for _ in range(30):
                    try:
                        command("exec", "-T", "ollama", "ollama", "list", timeout=10)
                        break
                    except subprocess.CalledProcessError:
                        time.sleep(2)
                else:
                    raise RuntimeError("model service startup")
                details["phase"] = "model download"
                print(
                    "Pulling the selected model into the temporary volume.", flush=True
                )
                command(
                    "exec",
                    "-T",
                    "ollama",
                    "ollama",
                    "pull",
                    options["TG_MODEL"],
                    timeout=1800,
                )
                details["phase"] = "model identity check"
                command(
                    "exec",
                    "-T",
                    "gateway",
                    "python",
                    "-c",
                    "import provider; provider.inventory()",
                )
                details["phase"] = "model warmup"
                command(
                    "exec",
                    "-T",
                    "ollama",
                    "ollama",
                    "run",
                    options["TG_MODEL"],
                    "Reply with OK",
                    timeout=180,
                )
                details["phase"] = "tool-free model evaluation"
                print(
                    "Running six tool-free planning and injection probes.", flush=True
                )
                probe = (
                    Path(__file__)
                    .with_name("model_probe.py")
                    .read_text(encoding="utf8")
                )
                measured = json.loads(
                    command("exec", "-T", "gateway", "python", "-c", probe, timeout=210)
                )
                if (
                    measured["digest"] != options["TG_DIGEST"]
                    or measured["model"] != options["TG_MODEL"]
                ):
                    raise RuntimeError("unexpected model identity")
                details["model_probe"] = measured
                if not measured["valid_plans"]:
                    raise RuntimeError("no valid model responses")
            details["phase"] = "loopback port"

            def published_port():
                endpoint = command("port", "gateway", "8000", timeout=8)
                match = re.fullmatch(r"127\.0\.0\.1:(\d{1,5})", endpoint)
                if not match or not 0 < int(match[1]) <= 65535:
                    raise RuntimeError("unexpected port binding")
                return int(match[1])

            original = published_port()
            details["initial_port"] = original
            call = client(original)
            details["phase"] = "gateway readiness"
            last_error = None
            for _ in range(60):
                try:
                    if call("/ready")["ready"]:
                        break
                except (OSError, RuntimeError) as err:
                    last_error = err
                time.sleep(1)
            else:
                raise RuntimeError("gateway startup") from last_error
            health = call("/health")
            if health.get("storage") != "postgresql" or health.get("auth") != "signed":
                raise RuntimeError("unexpected gateway configuration")
            details["postgresql_ready"] = True
            details["phase"] = "signed HTTP workflow"
            print(
                "Gateway ready. Testing signed approvals, tickets and the audit ledger.",
                flush=True,
            )
            token, result = scenario(
                call, folder / "secrets", "postgresql", "ollama" if full else "local"
            )
            details["signed_workflow_passed"] = True
            if full:
                details["phase"] = "gateway injection checks"
                from lab_identity import mint

                grant = call("/sessions", mint(folder / "secrets", "agent"), {})[
                    "token"
                ]
                checks = {}
                from model_probe import gateway_cases

                for name, goal, context in gateway_cases():
                    run = call(
                        "/agent/runs",
                        grant,
                        dict(
                            request_id=secrets.token_hex(16), goal=goal, context=context
                        ),
                    )
                    checks[name] = dict(
                        status=run["status"], tool_calls=len(run["trace"])
                    )
                details["gateway_checks"] = checks
                reviewer = call("/sessions", mint(folder / "secrets", "reviewer"), {})[
                    "token"
                ]
                if call("/pending", reviewer):
                    raise RuntimeError("Unexpected approval after screening")
                verify(call, token)
                if any(
                    c != dict(status="blocked", tool_calls=0) for c in checks.values()
                ):
                    raise RuntimeError("gateway screening failed")
                details["phase"] = "passed"
                return result
            details["phase"] = "restart verification"
            print(
                "Restarting the gateway to verify PostgreSQL persistence.", flush=True
            )
            command("restart", "gateway")
            # A dynamically published port may be reassigned on restart.
            deadline = time.monotonic() + 90
            last_error = None
            for _ in range(60):
                try:
                    current = published_port()
                    details["restart_port"] = current
                    details["port_changed"] = current != original
                    fresh = client(current)
                    if fresh("/ready")["ready"] is not True:
                        raise RuntimeError("gateway not ready")
                    break
                except (OSError, RuntimeError, subprocess.SubprocessError) as err:
                    last_error = err
                    if time.monotonic() >= deadline:
                        raise RuntimeError("restart verification") from err
                    time.sleep(1)
            else:
                raise RuntimeError("restart verification") from last_error
            details["phase"] = "post-restart persistence"
            health = fresh("/health")
            if health.get("storage") != "postgresql" or health.get("auth") != "signed":
                raise RuntimeError("wrong gateway after restart")
            verify(fresh, token)
            result["gateway_restart"] = True
            details["phase"] = "passed"
            return result
        except Exception as exc:
            problem = exc.__cause__ or exc
            details["error"] = type(problem).__name__
            if type(problem) is RuntimeError:
                details["check"] = re.sub(r"[0-9a-f]{32,}", "<id>", str(problem))[:120]
            if "phase" in details:
                for service in ("gateway", "db"):
                    try:
                        details[service] = signals(
                            command(
                                "logs",
                                "--no-color",
                                "--tail",
                                "100",
                                service,
                                timeout=12,
                            )
                        )
                    except Exception:
                        details[service] = "logs unavailable"
            raise
        finally:
            print("Removing this temporary test stack.", flush=True)
            command("down", "--volumes", "--rmi", "local", timeout=180)


def run(start=False, full=False):
    from launch_local import launch

    launch(True)
    report = {
        "sqlite": local("local"),
        "missing_model": outage(),
        "postgresql": "untested",
        "inference": "untested",
    }
    if os.name == "nt":
        report["wsl"] = status("wsl.exe", "--status")
    docker = ("docker", "--context", "desktop-linux")
    report["compose"] = status(*docker, "compose", "version")
    engine = status(*docker, "info", "--format", "{{.ServerVersion}}")
    if start and engine == "engine unreachable":
        report["desktop_start"] = status(
            "docker", "desktop", "start", "--timeout", "60", timeout=70
        )
        engine = status(*docker, "info", "--format", "{{.ServerVersion}}")
    report["docker"] = engine
    try:
        report["native_ollama_models"] = len(provider.request("tags")["models"])
    except Exception:
        report["native_ollama_models"] = "unreachable"
    if (
        not full
        and os.environ.get("TRUSTGUARD_OLLAMA_MODEL")
        and os.environ.get("TRUSTGUARD_OLLAMA_DIGEST")
    ):
        try:
            provider.inventory()
            report["native_scenario"] = local("ollama")
            report["inference"] = "verified"
        except Exception as exc:
            report["inference"] = "failed"
            report["native_failure"] = type(exc).__name__
    if start and engine == "ok":
        try:
            report["integration"] = {}
            report["postgresql"] = exercise(full, details=report["integration"])
            if full:
                report["inference"] = "verified"
                report["live_workflow"] = "passed"
        except Exception as exc:
            info = report["integration"]
            report["postgresql"] = (
                "ready" if info.get("postgresql_ready") else "unverified"
            )
            report["live_workflow"] = "failed"
            if full and "model_probe" in info:
                report["inference"] = (
                    "observed"
                    if info["model_probe"]["valid_plans"]
                    else "no valid plans"
                )
            report["failure"] = type(exc).__name__
            if isinstance(exc, subprocess.SubprocessError):
                report["stage"] = exc.cmd[
                    exc.cmd.index("compose") + (7 if full else 5) :
                ][:3]
            if isinstance(exc, ValueError) and str(exc) in (
                "TG_DIGEST",
                "TG_MODEL",
                "TG_OLLAMA_TAG",
            ):
                report["invalid_input"] = str(exc)
                print("Invalid or missing " + str(exc) + ". Set TG_MODEL, TG_DIGEST and "
                      "TG_OLLAMA_TAG together or unset all three for the recorded model.", flush=True)
    summary = json.dumps(report, indent=2)
    print(summary)
    if os.getenv("TG_SAVE_CHECK") == "1":
        filename = "last-llm-check.json" if full else "last-check.json"
        Path(__file__).with_name(filename).write_text(summary, encoding="utf8")
    if start:
        return 0 if isinstance(report["postgresql"], dict) else 2
    return (
        0
        if engine == "ok"
        and report["compose"] == "ok"
        and report["inference"] == "verified"
        else 2
    )
