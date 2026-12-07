"""The chart's Keycloak client Job (``deploy/helm/sentry-dam/files/keycloak_client.py``).

Runs the script's ``main`` against a fake of Keycloak's admin REST API, with the Kubernetes read of
the admin Secret stubbed: a first run makes the client, a second changes nothing but the secret it
sets, and no run logs a secret.
"""

from __future__ import annotations

import importlib.util
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "helm" / "sentry-dam" / "files" / "keycloak_client.py"
ADMIN_PASSWORD = "admin-password-0123"
CLIENT_SECRET = "client-secret-0123456789"


class FakeKeycloak:
    def __init__(self) -> None:
        self.clients: dict[str, dict] = {"rm": {"id": "rm", "clientId": "realm-management"}}
        self.default_scopes: dict[str, set[str]] = {}
        self.role_mappings: dict[str, set[str]] = {}
        self.users: dict[str, str] = {}

    def handle(self, method: str, path: str, query: dict, body: object) -> tuple[int, object]:
        if path == "/realms/master/protocol/openid-connect/token":
            ok = body.get("password") == [ADMIN_PASSWORD] and body.get("username") == ["admin"]
            return (200, {"access_token": "t"}) if ok else (401, {"error": "invalid_grant"})
        base = "/admin/realms/platform"
        if not path.startswith(base):
            return 404, None
        rest = path[len(base):]
        if rest == "/clients" and method == "GET":
            want = query.get("clientId", [None])[0]
            return 200, [c for c in self.clients.values() if c["clientId"] == want]
        if rest == "/clients" and method == "POST":
            cid = str(uuid.uuid4())
            self.clients[cid] = {**body, "id": cid}
            self.users[cid] = str(uuid.uuid4())
            return 201, None
        parts = rest.strip("/").split("/")
        if parts[0] == "clients" and len(parts) == 2:
            if method == "GET":
                return 200, dict(self.clients[parts[1]])
            if method == "PUT":
                self.clients[parts[1]] = body
                return 204, None
        if parts[0] == "client-scopes":
            return 200, [{"id": "s1", "name": "profile"}, {"id": "s2", "name": "kc-admin-api"}]
        if parts[0] == "clients" and parts[2:3] == ["default-client-scopes"]:
            self.default_scopes.setdefault(parts[1], set()).add(parts[3])
            return 204, None
        if parts[0] == "clients" and parts[2:] == ["service-account-user"]:
            return 200, {"id": self.users[parts[1]]}
        if parts[0] == "clients" and parts[1] == "rm" and parts[2] == "roles":
            return 200, {"id": f"r-{parts[3]}", "name": parts[3]}
        if parts[0] == "users" and method == "POST":
            self.role_mappings.setdefault(parts[1], set()).update(r["name"] for r in body)
            return 204, None
        return 404, None


@pytest.fixture
def keycloak():
    fake = FakeKeycloak()

    class Handler(BaseHTTPRequestHandler):
        def _do(self) -> None:
            url = urlparse(self.path)
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.headers.get("Content-Type", "").startswith("application/x-www-form-urlencoded"):
                body = parse_qs(raw.decode())
            else:
                body = json.loads(raw) if raw else None
            status, out = fake.handle(self.command, url.path, parse_qs(url.query), body)
            data = json.dumps(out).encode() if out is not None else b""
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = _do

        def log_message(self, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield fake, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def load(monkeypatch, url: str, tmp_path: Path):
    spec = importlib.util.spec_from_file_location("keycloak_client", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    secret_file = tmp_path / "secret"
    secret_file.write_text(CLIENT_SECRET)
    for k, v in {
        "KEYCLOAK_URL": url, "KEYCLOAK_REALM": "platform", "KEYCLOAK_CLIENT_ID": "sentry-policy",
        "KEYCLOAK_CLIENT_SECRET_FILE": str(secret_file), "ADMIN_SECRET_NAMESPACE": "default",
        "ADMIN_SECRET_NAME": "platform-keycloak-secrets", "ADMIN_PASSWORD_KEY": "KEYCLOAK_ADMIN_PASSWORD",
        "ADMIN_USERNAME": "admin",
    }.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(mod, "kube_secret", lambda ns, name: {"KEYCLOAK_ADMIN_PASSWORD": ADMIN_PASSWORD})
    return mod, secret_file


def test_makes_the_client_then_leaves_it_as_it_is(keycloak, monkeypatch, tmp_path, capsys):
    fake, url = keycloak
    mod, secret_file = load(monkeypatch, url, tmp_path)
    mod.main()
    (cid, client), = [(k, c) for k, c in fake.clients.items() if c["clientId"] == "sentry-policy"]
    assert client["secret"] == CLIENT_SECRET
    assert client["serviceAccountsEnabled"] is True and client["publicClient"] is False
    assert client["standardFlowEnabled"] is False and client["directAccessGrantsEnabled"] is False
    assert fake.default_scopes[cid] == {"s2"}
    assert fake.role_mappings[fake.users[cid]] == {"view-users", "view-realm"}

    secret_file.write_text("a-new-secret-987654321")
    mod.main()
    assert [c["clientId"] for c in fake.clients.values()].count("sentry-policy") == 1
    assert fake.clients[cid]["secret"] == "a-new-secret-987654321"

    out = capsys.readouterr().out
    events = [json.loads(line)["event"] for line in out.splitlines()]
    assert events.count("client-created") == 1 and events.count("client-updated") == 1
    for secret in (ADMIN_PASSWORD, CLIENT_SECRET, "a-new-secret-987654321"):
        assert secret not in out


def test_a_wrong_admin_password_fails_without_logging_it(keycloak, monkeypatch, tmp_path, capsys):
    _, url = keycloak
    mod, _ = load(monkeypatch, url, tmp_path)
    monkeypatch.setattr(mod, "kube_secret", lambda ns, name: {"KEYCLOAK_ADMIN_PASSWORD": "wrong-password-1"})
    with pytest.raises(mod.HttpError) as err:
        mod.main()
    assert err.value.status == 401
    assert "wrong-password-1" not in capsys.readouterr().out + str(err.value)
