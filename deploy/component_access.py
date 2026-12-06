"""Own only the port-forward processes started for a particular installation."""
from __future__ import annotations

import hashlib
import json
import os
import signal
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

from image_delivery import InstallError


def process_identity(pid: int) -> str | None:
    # Linux's start tick prevents a recycled PID from killing an unrelated
    # process. On hosts without /proc, leave processes alone at teardown.
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return None if fields[0] == "Z" else fields[19]
    except (OSError, IndexError):
        # POSIX hosts without procfs still expose process start time and argv.
        # Fail closed when that identity cannot be read.
        result = subprocess.run(["ps", "-p", str(pid), "-o", "lstart=", "-o", "args="],
                                text=True, capture_output=True)
        return hashlib.sha256(result.stdout.strip().encode()).hexdigest() if result.returncode == 0 and result.stdout.strip() else None


class Access:
    def __init__(self, kube, args):
        self.kube, self.args = kube, args
        self.directory = Path(os.environ.get("DG_STATE_DIR", Path.home() / ".local/state/data-governance"))
        identity = f"{kube.server}/{args.namespace}".encode()
        self.path = self.directory / (hashlib.sha256(identity).hexdigest()[:24] + ".json")
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.forward_ui = not args.for_rossoctl or args.ui_port != 8080 or args.ui_access == "forward"
        if args.ui_access == "gateway" and not args.for_rossoctl:
            raise InstallError("--ui-access gateway requires --for-rossoctl and an existing shared Gateway")
        if args.ui_access == "gateway" and args.ui_port != 8080:
            raise InstallError("shared Gateway access uses port 8080; use --ui-access forward for an alternate --ui-port")
        self.targets = []
        if self.forward_ui:
            self.targets.append(("ui", "data-governance-ui", [(args.ui_port, 8080)], args.namespace))
        if not args.for_rossoctl:
            self.targets.append(("otlp", "dg-otel-collector",
                                 [(args.otlp_grpc_port, 4317), (args.otlp_http_port, 4318)], args.namespace))

    def owns(self, entry: dict) -> bool:
        actual = process_identity(entry.get("pid", 0))
        return actual is not None and actual == entry.get("start")

    def preflight(self) -> None:
        ports = [port for _, _, pairs, _ in self.targets for port, _ in pairs]
        if len(set(ports)) != len(ports):
            raise InstallError("UI and OTLP local ports must be distinct")
        for port in ports:
            entry = next((entry for entry in self.state.get("forwards", [])
                          if entry.get("address") == self.args.bind_address and port in entry.get("ports", []) and self.owns(entry)), None)
            if entry:
                continue
            sock = socket.socket(socket.AF_INET6 if ":" in self.args.bind_address else socket.AF_INET)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((self.args.bind_address, port))
            except OSError as exc:
                raise InstallError(f"local access port {self.args.bind_address}:{port} is unavailable: {exc}; choose --ui-port/--otlp-grpc-port/--otlp-http-port or --bind-address") from exc
            finally:
                sock.close()

    def stop(self) -> None:
        entries = list(self.state.get("forwards", []))
        for entry in entries:
            if self.owns(entry):
                os.kill(entry["pid"], signal.SIGTERM)
        # Let owned listeners close before a rerun starts their replacements.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            busy = False
            for entry in entries:
                if not self.owns(entry):
                    continue
                for port in entry.get("ports", []):
                    sock = socket.socket(socket.AF_INET6 if ":" in entry["address"] else socket.AF_INET)
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    try:
                        sock.bind((entry["address"], port))
                    except OSError:
                        busy = True
                    finally:
                        sock.close()
            if not busy:
                break
            time.sleep(0.1)
        if self.path.exists():
            self.path.unlink()
        self.state = {}

    def start(self) -> None:
        self.stop()
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        entries = []
        try:
            for name, service, pairs, namespace in self.targets:
                logfile = self.path.with_suffix(f".{name}.log")
                argv = self.kube.argv + ["-n", namespace, "port-forward", "--address",
                                        self.args.bind_address, "service/" + service]
                argv.extend(f"{local}:{remote}" for local, remote in pairs)
                with logfile.open("w") as output:
                    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=output,
                                               stderr=subprocess.STDOUT, start_new_session=True)
                logfile.chmod(0o600)
                entry = {"pid": process.pid, "start": process_identity(process.pid),
                         "address": self.args.bind_address, "ports": [p for p, _ in pairs],
                         "command": argv, "log": str(logfile)}
                entries.append(entry)
                self.state = {"forwards": entries}
                self.path.write_text(json.dumps(self.state))
                self.path.chmod(0o600)
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise InstallError(f"UI/OTLP port-forward failed: {logfile.read_text().strip()}")
                    text = logfile.read_text()
                    if all(f":{local} -> {remote}" in text for local, remote in pairs):
                        entry["start"] = process_identity(process.pid)
                        self.path.write_text(json.dumps(self.state))
                        break
                    time.sleep(0.1)
                else:
                    raise InstallError(f"port-forward not ready; inspect {logfile}")
            self.verify_ui()
        except Exception:
            self.stop()
            raise

    def verify_ui(self) -> None:
        for name, service, pairs, _ in self.targets:
            ports = {local for local, _ in pairs}
            if not any(self.owns(entry) and entry.get("address") == self.args.bind_address and
                       ports <= set(entry.get("ports", [])) and "service/" + service in entry.get("command", [])
                       for entry in self.state.get("forwards", [])):
                raise InstallError(f"local {name} forward is stopped or unavailable; rerun component install to restore access")
        if self.forward_ui:
            host = f"[{self.args.bind_address}]" if ":" in self.args.bind_address else self.args.bind_address
        else:
            host = self.args.ui_hostname or ("dg.localtest.me" if self.args.namespace == "data-governance" else f"{self.args.namespace}.localtest.me")
        self.ui_url = f"http://{host}:{self.args.ui_port}/"
        # Do not let host proxy variables intercept loopback UI verification.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(self.ui_url + "healthz", timeout=10) as response:
                if response.status != 200:
                    raise InstallError(f"UI returned HTTP {response.status}")
        except Exception as exc:
            raise InstallError(f"UI is not reachable at {self.ui_url}; check local access/Gateway host mapping: {exc}") from exc

    def report(self) -> None:
        host = self.args.bind_address
        if ":" in host:
            host = f"[{host}]"
        ui_host = host if self.forward_ui else self.args.ui_hostname or ("dg.localtest.me" if self.args.namespace == "data-governance" else f"{self.args.namespace}.localtest.me")
        print(f"UI: http://{ui_host}:{self.args.ui_port}/")
        if not self.args.for_rossoctl:
            print(f"OTLP gRPC: {host}:{self.args.otlp_grpc_port}")
            print(f"OTLP HTTP: http://{host}:{self.args.otlp_http_port}/v1/traces")
            print(f"In-cluster OTLP: dg-otel-collector.{self.args.namespace}.svc.cluster.local:4317 (HTTP :4318)")
        else:
            print(f"In-cluster OTLP: otel-collector.{self.args.collector_namespace}.svc.cluster.local:4317")
        for entry in self.state.get("forwards", []):
            alive = "running" if self.owns(entry) else "stopped"
            print(f"  local forward PID {entry['pid']}: {alive}; log {entry['log']}")
