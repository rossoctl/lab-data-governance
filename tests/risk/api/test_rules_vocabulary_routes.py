"""`GET /risk/rules/schema` and `GET /risk/rules/entity-types` (issue #394).

A policy split reads dg's vocabulary from dg itself: the rule schema as dg
enforces it, and the classifier's entity table, whose every TAG, category and
regulatory tag must be a value of the schema's enums. Both are sentry's
(:mod:`sentry.vocabulary`, s-and-p-team/sentry#13): dg serves them as they are.
"""

from __future__ import annotations

from sentry import vocabulary

_SCHEMA = vocabulary.schema()


def test_the_schema_is_the_one_dg_enforces(client):
    response = client.get("/risk/rules/schema")
    assert response.status_code == 200 and response.headers["content-type"] == "application/json"
    body = response.json()
    assert body == _SCHEMA
    rule = body["$defs"]["rule"]["properties"]
    assert rule["source_text"]["type"] == "string"
    assert rule["unless"] == {"$ref": "#/$defs/ruleException"}
    assert set(body["$defs"]["ruleException"]["properties"]) == {"accessing_user_roles", "processing_agents"}


def test_the_entity_table_is_served_as_json(client):
    response = client.get("/risk/rules/entity-types")
    assert response.status_code == 200
    rows = response.json()["entity_types"]
    email = next(r for r in rows if r["tag"] == "EMAIL")
    assert email == {"tag": "EMAIL", "entity_type": "Email", "category": "person.contact", "domain": "person",
                     "data_type": "data", "regulatory_tags": ["PII"], "description": "any email", "detail": ""}
    assert next(r for r in rows if r["tag"] == "MRN")["regulatory_tags"] == ["PII", "PHI"]
    assert len({r["tag"] for r in rows}) == len(rows)
    assert response.json() == vocabulary.entity_types()


def test_every_tag_category_and_regulatory_tag_is_in_the_schema(client):
    rows = client.get("/risk/rules/entity-types").json()["entity_types"]
    schema = client.get("/risk/rules/schema").json()["$defs"]
    entities = set(schema["entityTypeValues"]["enum"])
    categories = set(schema["categoryValues"]["enum"])
    tags = set(schema["regulatoryTagsValues"]["enum"])
    assert [r["tag"] for r in rows if r["tag"] not in entities] == []
    assert [r["category"] for r in rows if r["category"] not in categories] == []
    assert [t for r in rows for t in r["regulatory_tags"] if t not in tags] == []
    assert entities - {""} <= {r["tag"] for r in rows}


def test_the_vocabulary_routes_are_not_read_as_rule_ids(client):
    assert client.get("/risk/rules/schema").json().get("error") is None
    assert client.get("/risk/rules/entity-types").json().get("error") is None
