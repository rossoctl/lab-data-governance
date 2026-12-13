"""Readable views of stored interpretation. Original capture bytes never enter this module."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from urllib.parse import urlencode

from data_governance import json_numbers

# Keep previews short enough to scan. The additional encoded reply bound
# applies to metadata, source locations, and the previews together.
TEXT_PREVIEW_CHARS = 4_096
JSON_PREVIEW_BYTES = 16_384
READABLE_REPLY_BYTES = 8 * 1024 * 1024


def _pinned(path: str, token: str) -> str:
    return f"{path}?{urlencode({'expected_change_token': token})}"


def _json_bytes(value: object) -> bytes:
    return json_numbers.dumps(value).encode("ascii")


def item_id(stored_id: str) -> str:
    """Give stored items a public ID that fits a single URL component."""
    return hashlib.sha256(stored_id.encode()).hexdigest()


def value_id(section: str, stored_id: str, field: str) -> str:
    return hashlib.sha256(_json_bytes([section, stored_id, field])).hexdigest()


def _field_location(source: dict, field: str) -> dict:
    if not source or "event_index" in source:
        return source
    return source | {"json_pointer": source["json_pointer"] + "/" + field}


@dataclass(frozen=True)
class Value:
    id: str
    label: str
    kind: str
    value: object
    source: dict

    def download(self) -> tuple[bytes, str, str]:
        if self.kind == "text":
            try:
                return self.value.encode("utf-8"), "text/plain", "txt"
            except UnicodeEncodeError:
                # An escaped lone surrogate in JSON has no UTF-8 text form.
                pass
        return _json_bytes(self.value), "application/json", "json"

    def metadata(self, *, encoded: bytes | None = None) -> dict:
        if encoded is None:
            encoded, _, _ = self.download()
        size = {"encoded_bytes": len(encoded)}
        if self.kind == "text":
            size["characters"] = len(self.value)
        primary = {key: val for key, val in self.source.items() if key != "contributors"}
        return {
            "id": self.id, "label": self.label, "kind": self.kind, "size": size,
            "source_locations": [primary, *self.source.get("contributors", [])] if primary else [],
            "trace_limited": bool(primary.get("trace_limited")),
            "contributors_omitted": primary.get("contributors_omitted", 0),
        }

    def links(self, leg: str, token: str) -> dict:
        path = f"{leg}/values/{self.id}"
        return {"full_value": _pinned(path, token), "download": _pinned(f"{path}/download", token)}

    def preview(self, leg: str, token: str, *, show: bool) -> dict:
        encoded, _, _ = self.download()
        metadata = self.metadata(encoded=encoded)
        if not show:
            snippet, shortened = None, True
        elif self.kind == "text":
            snippet = self.value[:TEXT_PREVIEW_CHARS]
            shortened = len(snippet) < metadata["size"]["characters"]
        else:
            shortened = metadata["size"]["encoded_bytes"] > JSON_PREVIEW_BYTES
            snippet = None if shortened else self.value
        # Links pin the source state, including when a value has no preview.
        result = metadata | {
            "preview": snippet, "display_shortened": shortened, "links": self.links(leg, token),
        }
        if self.kind != "text" and not shortened:
            result["preview_json"] = encoded.decode("ascii")
        return result

    def full(self) -> dict:
        encoded, _, _ = self.download()
        result = self.metadata(encoded=encoded) | {"value": self.value}
        # Send the stored JSON representation for display as well as the
        # typed value. Browser numbers cannot represent every JSON integer.
        if self.kind != "text":
            result["value_json"] = encoded.decode("ascii")
        return result


class ContentView:
    def __init__(self, content: dict, leg: str, token: str):
        self.leg = leg
        self.token = token
        self.summary = {key: val for key, val in content.items() if key not in {"context", "items", "tools"}}
        coverage = dict(self.summary["coverage"])
        coverage["extraction_omitted"] = (
            any(section["omitted"] for section in coverage["counts"].values())
            or any(
                diagnostic["code"] in {
                    "phase_byte_limit", "nesting_limit", "json_node_limit", "number_limit", "identity_limit",
                }
                for diagnostic in content["diagnostics"]
            )
            or bool(coverage.get("events_omitted"))
        )
        self.summary["coverage"] = coverage
        # The error item retains its sourced value. The duplicate provider
        # summary must also stay bounded when the selected item was omitted.
        provider = dict(self.summary["provider"])
        for key in ("error", "incomplete_reason"):
            if len(_json_bytes(provider.get(key))) > JSON_PREVIEW_BYTES:
                provider[key] = None
                provider[f"{key}_display_shortened"] = True
        self.summary["provider"] = provider
        self.items: dict[str, dict] = {}
        self.values: dict[str, Value] = {}
        self.entries: list[tuple[str, dict]] = []
        for section in ("context", "items", "tools"):
            for stored in content[section]:
                record = self._item(section, stored)
                self.entries.append((section, record))

    def _item(self, section: str, stored: dict) -> dict:
        key = item_id(stored["id"])
        item = stored | {"id": key}
        match = stored.get("match")
        if match and match["item_id"] is not None:
            item["match"] = match | {"item_id": item_id(match["item_id"])}
        source = stored.get("source", {})
        values = []

        def preview(field: str, label: str, value: object, origin: dict, kind: str | None = None,
                    *, show: bool = True) -> dict:
            key = value_id(section, stored["id"], field)
            selected = Value(key, label, kind or ("text" if isinstance(value, str) else "json"), value, origin)
            self.values[key] = selected
            result = selected.preview(self.leg, self.token, show=show)
            values.append(result)
            return result

        if section == "tools":
            item["kind"] = "tool_definition"
            definition = {key: stored[key] for key in ("type", "name", "namespace", "description", "input_schema",
                                                         "custom_format", "strict") if stored.get(key) is not None}
            if definition:
                preview("definition", "Definition", definition, source, show=False)
            for field, label, provider_field in (("description", "Description", "description"),
                                                 ("input_schema", "Input schema", "parameters"),
                                                 ("custom_format", "Custom format", "format")):
                if stored.get(field) is not None:
                    value = preview(field, label, stored[field], _field_location(source, provider_field))
                    if value["display_shortened"]:
                        item[field] = None
        for field, kind, label in (("reference", "reference", "Reference"), ("error", "json", "Provider error")):
            if field in stored:
                value = preview(field, label, stored[field], source, kind)
                if value["display_shortened"]:
                    item[field] = None
        if "content" in stored:
            item["content"] = []
            for index, original in enumerate(stored["content"]):
                part = dict(original)
                for field, label, kind in (("text", "Text", "text"), ("reference", "Reference", "reference"),
                                           ("value", "Opaque content", "opaque")):
                    if field in part and part.get("disposition") != "unsupported":
                        value = preview(f"content/{index}/{field}", label, part[field], part["source"], kind)
                        if value["display_shortened"]:
                            part[field] = None
                item["content"].append(part)
        if "output" in stored and stored["output"].get("availability") == "supplied":
            output = dict(stored["output"])
            field = "literal" if output["format"] == "literal" else "value"
            origin = output.get("source") or _field_location(source, "output")
            value = preview("output", "Reported output", output[field], origin)
            if value["display_shortened"]:
                output.update(literal=None, value=None)
            item["output"] = output
        if error := stored.get("tool_error"):
            value = preview("tool_error", "Reported tool error", error["value"], error["source"])
            item["tool_error"] = error | {"value": value["preview"]}
        if "input" in stored:
            tool_input = dict(stored["input"])
            field = "input" if tool_input.get("format") == "literal" else "arguments"
            origin = tool_input.get("source") or _field_location(source, field)
            if tool_input.get("literal") is not None:
                value = preview("input/literal", "Tool input" if field == "input" else "Literal arguments",
                                tool_input["literal"], origin)
                if value["display_shortened"]:
                    tool_input["literal"] = None
            if field == "arguments" and isinstance(stored["input"].get("literal"), str) and tool_input["status"] == "complete":
                value = preview("input/value", "Parsed arguments", tool_input["value"], origin, "json")
                if value["display_shortened"]:
                    tool_input["value"] = None
            item["input"] = tool_input
        item["values"] = values
        item["links"] = {"self": _pinned(f"{self.leg}/content/items/{key}", self.token)}
        item["section"] = section
        self.items[key] = item
        return item
