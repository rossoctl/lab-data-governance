"""Who may write policies and destinations (#419's review, S1; data_governance/risk/api/writers.py).

Each writer has its own bearer token (Secret ``dg-writer-tokens``, one key per writer, mounted at
``RISK_WRITER_TOKENS_DIR``). The writer is the token's, never the body's; a writer replaces only the scopes it wrote
and only its own destination source. Without a valid token every write is refused, and with no token configured at
all every write is refused and the API logs why. Reads need no token.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

import psycopg
import pytest
from starlette.testclient import TestClient

from data_governance import db
from data_governance.api import build_app
from data_governance.risk import config as risk_config

pytestmark = pytest.mark.opa

ORG = "/risk/rules/written/organisation"
AGENT = "/risk/rules/written/agents/team1/qa-bot"


@pytest.fixture()
def configured_db(migrated_dsn: str) -> Iterator[str]:
    db.close_pool()
    db.configure(migrated_dsn)
    try:
        yield migrated_dsn
    finally:
        db.close_pool()


@pytest.fixture()
def app(configured_db, opa_client, opa_base_url, monkeypatch, writer_tokens):
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", True)
    monkeypatch.setattr(risk_config, "OPA_BASE_URL", opa_base_url)
    return build_app(publish_written_rules=False)


def _write(scope=None, writer=None, text="Email addresses must never be posted to GitHub."):
    body = {"policy": {"name": "Security policy", "version": "v1"}, "scope": scope or {"kind": "organisation"},
            "rules": [{"rule_id": "R1", "source_text": text, "data_items": [{"list_of_entities": ["EMAIL"]}],
                       "data_destinations": [{"data_destination_types": ["github"]}],
                       "rule_decision": {"enforcement_type": "block", "explanation": text, "confidence": 1.0}}],
            "unclear": []}
    if writer is not None:
        body["writer"] = writer
    return body


_ENTRY = {"host_pattern": "tool.example", "data_destination_types": ["external_api"],
          "data_destination_category": "external", "data_destination_trust_level": "UNTRUSTED_EXTERNAL"}


def _stored_writer(dsn: str, kind: str = "organisation", agent: str = "") -> str | None:
    with psycopg.connect(dsn) as conn:
        row = conn.execute("SELECT writer FROM written_rules WHERE scope_kind = %s AND agent_name = %s",
                           (kind, agent)).fetchone()
    return row[0] if row else None


def test_with_no_writer_token_configured_every_write_is_refused_and_logged(app, caplog) -> None:
    client = TestClient(app, headers={"Authorization": "Bearer anything"})
    with caplog.at_level(logging.WARNING):
        assert client.put(ORG, json=_write()).status_code == 403
        assert client.put("/risk/destinations/sentry", json={"entries": [_ENTRY]}).status_code == 403
        assert client.delete("/risk/destinations/sentry").status_code == 403
    assert "no writer token is configured" in caplog.text
    assert client.get("/risk/destinations").status_code == 200        # reads stay as they are


def test_the_api_says_at_start_that_nobody_can_write(configured_db, monkeypatch, writer_tokens, caplog) -> None:
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", True)
    with caplog.at_level(logging.ERROR):
        build_app(publish_written_rules=False)
    assert "no writer token is configured" in caplog.text


@pytest.mark.parametrize("header", [None, "Bearer wrong", "Basic dG9rZW4tb2Ytc2VudHJ5", "Bearer "])
def test_a_write_without_a_valid_token_is_401(app, writer_tokens, header) -> None:
    writer_tokens("sentry")
    client = TestClient(app, headers={"Authorization": header} if header else {})
    for response in (client.put(ORG, json=_write()), client.put(AGENT, json=_write(
            {"kind": "agent", "processing_agents": ["team1/qa-bot"]})),
            client.put("/risk/destinations/sentry", json={"entries": [_ENTRY]}),
            client.delete("/risk/destinations/sentry")):
        assert response.status_code == 401, response.text
        assert response.headers["www-authenticate"] == "Bearer"
    assert client.get(ORG).status_code == 404                          # a read needs no token


def test_the_writer_is_the_token_s_never_the_body_s(app, writer_tokens, configured_db) -> None:
    client = TestClient(app, headers=writer_tokens("sentry"))
    refused = client.put(ORG, json=_write(writer="operator-tool"))
    assert refused.status_code == 403 and "writer" in refused.json()["detail"]
    assert _stored_writer(configured_db) is None
    assert client.put(ORG, json=_write()).status_code == 200            # no writer in the body: the token's
    assert _stored_writer(configured_db) == "sentry"
    assert client.get(ORG).json()["writer"] == "sentry"


def test_a_writer_replaces_only_the_scopes_it_wrote(app, writer_tokens, configured_db) -> None:
    sentry = TestClient(app, headers=writer_tokens("sentry"))
    tool = TestClient(app, headers=writer_tokens("operator-tool"))
    agent_scope = {"kind": "agent", "processing_agents": ["team1/qa-bot"]}
    assert sentry.put(ORG, json=_write(writer="sentry")).status_code == 200
    assert tool.put(AGENT, json=_write(agent_scope)).status_code == 200

    refused = tool.put(ORG, json=_write(text="Anything goes."))
    assert refused.status_code == 403 and "sentry" in refused.json()["detail"]
    assert sentry.put(AGENT, json=_write(agent_scope, text="Anything goes.")).status_code == 403
    assert sentry.get(ORG).json()["rules"][0]["source_text"] == "Email addresses must never be posted to GitHub."
    assert sentry.put(ORG, json=_write(text="SSNs stay inside.")).status_code == 200
    assert _stored_writer(configured_db) == "sentry"
    assert _stored_writer(configured_db, "agent", "team1:qa-bot") == "operator-tool"


def test_a_writer_writes_and_deletes_only_its_own_destination_source(app, writer_tokens) -> None:
    sentry = TestClient(app, headers=writer_tokens("sentry"))
    tool = TestClient(app, headers=writer_tokens("operator-tool"))
    assert tool.put("/risk/destinations/operator-tool", json={"entries": [_ENTRY]}).status_code == 200
    assert sentry.put("/risk/destinations/operator-tool", json={"entries": []}).status_code == 403
    assert sentry.delete("/risk/destinations/operator-tool").status_code == 403
    assert [e["source"] for e in sentry.get("/risk/destinations").json()["entries"]
            if e["source"] != "operator"] == ["operator-tool"]
    assert tool.delete("/risk/destinations/operator-tool").json()["removed"] == 1


def test_a_token_file_that_is_not_a_writer_is_skipped(app, writer_tokens) -> None:
    writer_tokens("sentry")
    (writer_tokens.directory / "operator").write_text("token-of-operator\n")    # the catalogue file's name
    (writer_tokens.directory / "empty").write_text("\n")
    (writer_tokens.directory / "..data").mkdir()                                # a Secret volume's own entry
    for header in ({"Authorization": "Bearer token-of-operator"}, {"Authorization": "Bearer "}):
        assert TestClient(app, headers=header).put("/risk/destinations/empty", json={"entries": []}).status_code == 401


# --- one connection per write (#419's re-review) --------------------------------------------------------


def test_a_write_succeeds_and_publishes_on_a_pool_of_one_connection(migrated_dsn, opa_client, opa_base_url,
                                                                    monkeypatch, writer_tokens) -> None:
    """DB_POOL_MAX_SIZE=1 is supported: the ownership check runs on the store's own connection, so an authorized
    write takes one connection, never two (it raised PoolTimeout before publishing)."""
    import httpx

    db.close_pool()
    db.configure(migrated_dsn, min_size=1, max_size=1, timeout=3)
    try:
        monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", True)
        monkeypatch.setattr(risk_config, "OPA_BASE_URL", opa_base_url)
        client = TestClient(build_app(publish_written_rules=False), headers=writer_tokens("sentry"))
        response = client.put(ORG, json=_write())
        assert response.status_code == 200, response.text
        served = httpx.get(f"{opa_base_url}/v1/policies/{risk_config.OPA_POLICY_ID}").json()["result"]["raw"]
        assert "org/R1" in served
        # and the owner check still refuses another writer, on that one connection
        other = TestClient(build_app(publish_written_rules=False), headers=writer_tokens("other"))
        assert other.put(ORG, json=_write()).status_code == 403
        assert _stored_writer(migrated_dsn) == "sentry"
    finally:
        db.close_pool()
