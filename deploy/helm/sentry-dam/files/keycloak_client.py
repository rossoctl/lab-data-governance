"""Make Sentry's Keycloak client, idempotently, through Keycloak's admin REST API.

Run by the chart's post-install/upgrade hook Job. It:

1. reads the admin password (and optionally user name) from a Secret, through the Kubernetes
   API with the Job's ServiceAccount, so the credential is never mounted or logged;
2. takes an admin token from the admin realm (password grant, ``admin-cli``);
3. creates the confidential client ``KEYCLOAK_CLIENT_ID`` in ``KEYCLOAK_REALM`` with the secret in
   ``KEYCLOAK_CLIENT_SECRET_FILE``, or brings an existing one to that secret and these settings:
   service account on, no browser or password flow;
4. adds the realm's ``kc-admin-api`` client scope to its default scopes (Keycloak 26.8.2+ takes
   only tokens with it on the Admin REST API), when the realm has that scope;
5. gives its service account the ``realm-management`` roles in ``KEYCLOAK_CLIENT_ROLES``.

Every step is safe to repeat. Standard library only. Logs one JSON object per line, never a
secret or a response body.
"""

from __future__ import annotations

import base64
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SA = "/var/run/secrets/kubernetes.io/serviceaccount"


def log(event: str, **fields: object) -> None:
    print(json.dumps({"event": event, **fields}), flush=True)


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        log("config-invalid", missing=name)
        sys.exit(2)
    return value


class HttpError(Exception):
    def __init__(self, method: str, url: str, status: int) -> None:
        super().__init__(f"{method} {url} answered {status}")
        self.status = status


def request(method: str, url: str, *, token: str | None = None, body: object = None,
            form: dict[str, str] | None = None, context: ssl.SSLContext | None = None) -> object:
    headers = {"Accept": "application/json"}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    # The URL is logged without its query; bodies never are.
    shown = url.split("?", 1)[0]
    try:
        with urllib.request.urlopen(req, timeout=20, context=context) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as err:
        raise HttpError(method, shown, err.code) from None
    return json.loads(raw) if raw else None


def kube_secret(namespace: str, name: str) -> dict[str, str]:
    host = os.environ["KUBERNETES_SERVICE_HOST"]
    if ":" in host:
        host = f"[{host}]"
    port = os.environ.get("KUBERNETES_SERVICE_PORT", "443")
    with open(f"{SA}/token") as fh:
        token = fh.read().strip()
    context = ssl.create_default_context(cafile=f"{SA}/ca.crt")
    url = f"https://{host}:{port}/api/v1/namespaces/{namespace}/secrets/{name}"
    secret = request("GET", url, token=token, context=context)
    return {k: base64.b64decode(v).decode() for k, v in (secret.get("data") or {}).items()}


def main() -> None:
    kc = env("KEYCLOAK_URL").rstrip("/")
    realm = env("KEYCLOAK_REALM", "platform")
    client_id = env("KEYCLOAK_CLIENT_ID", "sentry-policy")
    roles = [r.strip() for r in env("KEYCLOAK_CLIENT_ROLES", "view-users,view-realm").split(",") if r.strip()]
    admin_realm = env("KEYCLOAK_ADMIN_REALM", "master")
    admin_client = env("KEYCLOAK_ADMIN_CLIENT_ID", "admin-cli")
    with open(env("KEYCLOAK_CLIENT_SECRET_FILE")) as fh:
        client_secret = fh.read().strip()
    if not client_secret:
        log("config-invalid", missing="client secret (empty file)")
        sys.exit(2)

    admin = kube_secret(env("ADMIN_SECRET_NAMESPACE"), env("ADMIN_SECRET_NAME"))
    password = admin.get(env("ADMIN_PASSWORD_KEY"), "")
    user_key = os.environ.get("ADMIN_USERNAME_KEY", "")
    username = admin.get(user_key, "") if user_key else env("ADMIN_USERNAME", "admin")
    if not password or not username:
        log("admin-credential-missing", secret=os.environ["ADMIN_SECRET_NAME"])
        sys.exit(1)
    del admin

    token = request("POST", f"{kc}/realms/{admin_realm}/protocol/openid-connect/token",
                    form={"grant_type": "password", "client_id": admin_client,
                          "username": username, "password": password})["access_token"]
    del password
    base = f"{kc}/admin/realms/{realm}"
    q = urllib.parse.quote

    wanted = {
        "clientId": client_id,
        "enabled": True,
        "protocol": "openid-connect",
        "publicClient": False,
        "clientAuthenticatorType": "client-secret",
        "secret": client_secret,
        "serviceAccountsEnabled": True,
        "standardFlowEnabled": False,
        "implicitFlowEnabled": False,
        "directAccessGrantsEnabled": False,
    }
    found = request("GET", f"{base}/clients?clientId={q(client_id)}", token=token)
    if found:
        cid = found[0]["id"]
        current = request("GET", f"{base}/clients/{cid}", token=token)
        current.update(wanted)
        request("PUT", f"{base}/clients/{cid}", token=token, body=current)
        log("client-updated", client=client_id, realm=realm)
    else:
        request("POST", f"{base}/clients", token=token, body=wanted)
        cid = request("GET", f"{base}/clients?clientId={q(client_id)}", token=token)[0]["id"]
        log("client-created", client=client_id, realm=realm)

    scopes = request("GET", f"{base}/client-scopes", token=token)
    scope = next((s for s in scopes if s.get("name") == "kc-admin-api"), None)
    if scope:
        request("PUT", f"{base}/clients/{cid}/default-client-scopes/{scope['id']}", token=token)
        log("scope-added", scope="kc-admin-api")
    else:
        log("scope-absent", scope="kc-admin-api")

    user = request("GET", f"{base}/clients/{cid}/service-account-user", token=token)
    rm = request("GET", f"{base}/clients?clientId=realm-management", token=token)[0]["id"]
    reps = [request("GET", f"{base}/clients/{rm}/roles/{q(r)}", token=token) for r in roles]
    request("POST", f"{base}/users/{user['id']}/role-mappings/clients/{rm}", token=token,
            body=[{"id": r["id"], "name": r["name"]} for r in reps])
    log("roles-granted", roles=roles)
    log("done", client=client_id)


if __name__ == "__main__":
    attempts = int(os.environ.get("ATTEMPTS", "30"))
    for attempt in range(1, attempts + 1):
        try:
            main()
            break
        except HttpError as err:
            # The message names only method, URL and status. A 4xx will not get better.
            if err.status < 500:
                log("failed", error=str(err))
                sys.exit(1)
            log("retry", attempt=attempt, error=str(err))
            if attempt == attempts:
                sys.exit(1)
            time.sleep(10)
        except (urllib.error.URLError, ConnectionError, TimeoutError) as err:
            # Keycloak may still be starting.
            log("retry", attempt=attempt, error=type(err).__name__)
            if attempt == attempts:
                sys.exit(1)
            time.sleep(10)
