"""Informational interpretation of captured Responses content for human review."""

from __future__ import annotations

import copy
import json
import re
from collections import Counter
from decimal import Decimal

from data_governance.json_numbers import decimal_number

from .bounded_json import OMITTED, TEXT_PART_TYPES, JsonRecovery


_JSON_WHITESPACE = re.compile(r"[ \t\r\n]*")
_MEMBER_SEPARATOR = re.compile(r"[ \t\r\n]*:")
_OPAQUE_TYPES = {
    "input_image", "image", "input_audio", "output_audio", "audio", "audio_reference",
    "input_video", "output_video", "video", "input_file", "output_file", "file", "file_reference",
}
_OPAQUE_FIELDS = {
    "file_id", "image_url", "audio_url", "video_url", "file_url", "filename", "detail", "id",
    "format", "input_audio", "file_data", "data",
}


DEFAULT_LIMITS = {
    "max_depth": 64,
    "max_json_nodes": 100_000,
    "max_number_chars": 256,
    "max_items": 2048,
    "max_tools": 512,
    "max_content_parts": 4096,
    "max_diagnostics": 128,
    "max_sse_events": 100_000,
    "max_contributors_per_value": 64,
    "max_contributors": 4096,
}


def _reject_constant(value):
    raise ValueError("Non-JSON numeric constant")


class _RepeatedMembers(dict):
    """Retain member occurrences while exposing the ordinary JSON object interface."""

    def __init__(self, members):
        super().__init__(members)
        self.members = members


def _wire_object(members):
    value = dict(members)
    return value if len(value) == len(members) else _RepeatedMembers(members)


def _reported_members(value):
    if isinstance(value, _RepeatedMembers):
        repeats = Counter(key for key, _ in value.members)
        for index, (key, member) in enumerate(value.members):
            yield key, member, index if repeats[key] > 1 else None
    else:
        for key, member in value.items():
            yield key, member, None


_JSON_DECODER = json.JSONDecoder(
    parse_constant=_reject_constant, parse_float=decimal_number, object_pairs_hook=_wire_object,
)
_LITERAL_DECODER = json.JSONDecoder(parse_constant=_reject_constant, parse_float=decimal_number)


def _json(value):
    return _JSON_DECODER.decode(value)


def _complete_value(text, start, separators):
    value, literal_end = _JSON_DECODER.raw_decode(text, start)
    end = _JSON_WHITESPACE.match(text, literal_end).end()
    if end < len(text):
        if text[end] not in separators:
            raise ValueError("Missing separator")
    elif literal_end == end and type(value) in {int, Decimal}:
        # A digit at the end of the capture can still belong to a longer number.
        raise ValueError("Unterminated number")
    return value, end


def _array_prefix(text, start):
    values = []
    while start < len(text):
        start = _JSON_WHITESPACE.match(text, start).end()
        try:
            value, end = _complete_value(text, start, ",]")
        except (ValueError, RecursionError):
            break
        values.append(value)
        if text[end:end + 1] != ",":
            break
        start = end + 1
    return values


def _object_prefix(text):
    """Read closed members and closed array entries present in a JSON prefix."""
    start = _JSON_WHITESPACE.match(text).end()
    members = []
    pointer = ""
    if text[start:start + 1] != "{":
        return {}, pointer
    start += 1
    while start < len(text):
        start = _JSON_WHITESPACE.match(text, start).end()
        try:
            key, end = _JSON_DECODER.raw_decode(text, start)
        except (ValueError, RecursionError):
            break
        if not isinstance(key, str):
            break
        pointer = "/" + key.replace("~", "~0").replace("/", "~1")
        separator = _MEMBER_SEPARATOR.match(text, end)
        if separator is None:
            break
        start = _JSON_WHITESPACE.match(text, separator.end()).end()
        try:
            value, end = _complete_value(text, start, ",}")
        except (ValueError, RecursionError):
            if key in {"output", "instructions", "tools"} and text[start:start + 1] == "[":
                values = _array_prefix(text, start + 1)
                members.append((key, values))
                pointer += "/" + str(len(values))
            break
        members.append((key, value))
        if text[end:end + 1] != ",":
            break
        pointer = ""
        start = end + 1
    return _wire_object(members), pointer


def empty_view(phase, status_code=0):
    """The shared v1 envelope for interpretation and diagnostic-only results."""
    return {
        "schema_version": 1, "format": "unknown", "status": "queued",
        "source": {"examined_bytes": 0}, "model": "",
        "provider": {
            "status": "failed" if phase == "response" and status_code >= 400 else "unknown",
            "response_id": None, "error": None, "incomplete_reason": None,
            "http_status": (status_code or None) if phase == "response" else None,
            "sources": {},
        },
        "context": [], "items": [], "tools": [], "diagnostics": [],
    }


class ReviewParser:
    """Interpret captured bytes once the capture ends, with or without transport EOF."""

    def __init__(self, phase, content_type="", status_code=0, limits=None):
        if phase not in {"request", "response"}:
            raise ValueError("Phase must be request or response")
        self.limits = dict(DEFAULT_LIMITS)
        if limits:
            for key, value in limits.items():
                if key not in self.limits or isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                    raise ValueError("Parser limits must be known positive integer limits")
                self.limits[key] = value
        self.phase = phase
        self.content_type = content_type
        self.status_code = status_code
        self._metadata_claims = []
        self._buffer = bytearray()
        self._finished = False
        self._content_parts = 0
        self._matching_limited = False
        self._diagnostic_limited = False
        self._diagnostics_omitted = 0
        self._partial = False
        self._inventory_unknown = False
        self._omissions: dict[str, int] = {}
        self._omission_codes: set[str] = set()
        self._seen_item_ids = set()
        self._source_context = {}
        self._body_sources = {}
        self._complete_inputs = set()
        self._sse_trace_omissions = 0
        self._id_prefix = None
        self._view = empty_view(phase, status_code)

    def feed(self, chunk: bytes):
        if self._finished:
            raise ValueError("Cannot feed a finished parser")
        self._buffer.extend(chunk)

    def finish(self, *, transport_ended=True):
        if self._finished:
            return
        self._finished = True
        self._view["source"]["examined_bytes"] = len(self._buffer)
        if not transport_ended:
            self._view["status"] = "partial"
            self._diagnostic(
                "capture_ended_without_eof", "Capture ended before response transport EOF.", "",
                severity="informational", partial=False,
            )
        media_type = self.content_type.split(";", 1)[0].strip().lower()
        if self.phase == "response" and media_type == "text/event-stream":
            from .review_stream import ResponsesStream

            try:
                ResponsesStream(self).finish(self._buffer, transport_ended=transport_ended)
            finally:
                self._buffer.clear()
            return
        if media_type and media_type != "application/json" and not media_type.endswith("+json"):
            self._buffer.clear()
            self._view["status"] = "unsupported"
            self._diagnostic("unsupported_format", "This wire format is not supported.", "",
                             severity="informational", partial=False)
            return
        try:
            text = self._buffer.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            if transport_ended:
                self._view["status"] = "failed"
                self._diagnostic("invalid_utf8", "Captured JSON is not valid UTF-8.", "")
                return
            text = self._buffer[:error.start].decode("utf-8-sig")
            self._inventory_unknown = True
            self._diagnostic(
                "incomplete_utf8_prefix", "Only the leading UTF-8 bytes could be decoded before capture ended.", "",
            )
        finally:
            self._buffer.clear()
        if transport_ended and not text.strip():
            self._view["status"] = "unavailable"
            self._diagnostic("empty_payload", "No payload content was captured.", "", partial=False)
            return
        limit = self._scan_limits(text)
        if limit:
            payload = self._recover_limited_json(text, limit, transport_ended=transport_ended)
        else:
            try:
                payload = _json(text)
            except (ValueError, RecursionError):
                if transport_ended and self.phase == "request":
                    self._view["status"] = "failed"
                    self._diagnostic("malformed_json", "Captured payload is not valid supported JSON.", "")
                    return
                payload, pointer = _object_prefix(text)
                self._report_json_prefix(pointer, transport_ended)
        if transport_ended and self._view["status"] == "failed" and isinstance(payload, dict):
            selected_fields = (
                "output", "error", "incomplete_details", "tools", "instructions", "conversation", "previous_response_id",
            )
            if payload.get("status") == "completed" and not any(payload.get(key) for key in selected_fields):
                # An isolated completion label does not resolve a truncated response.
                payload.pop("status")
        request_keys = {"input", "instructions", "tools", "previous_response_id", "conversation"}
        responses_shape = isinstance(payload, dict) and (
            bool(request_keys & payload.keys()) if self.phase == "request"
            else "output" in payload or payload.get("object") == "response" or payload.get("error") is not None
        )
        if isinstance(payload, dict):
            self._capture_metadata(payload, "")
        if not responses_shape:
            if self._inventory_unknown:
                return
            self._view["status"] = "unsupported"
            self._diagnostic("unsupported_format", "JSON is not a recognized Responses payload or error envelope.",
                             "", severity="informational", partial=False)
            return
        self._view["format"] = "responses_json"
        if self._view["status"] == "queued":
            self._view["status"] = "complete"
        self._interpret_payload(payload, transport_ended=transport_ended)

    def _capture_metadata(self, payload, pointer):
        metadata_pointer = pointer + "/client_metadata"
        for key, metadata, container_occurrence in _reported_members(payload):
            if key != "client_metadata" or metadata is None:
                continue
            if not isinstance(metadata, dict):
                self._diagnostic(
                    "invalid_client_metadata", "Client metadata must be an object.", metadata_pointer, partial=False,
                )
                continue
            for member, literal, occurrence in _reported_members(metadata):
                source = self._source(metadata_pointer + "/" + member.replace("~", "~0").replace("/", "~1"))
                if container_occurrence is not None:
                    source["container_occurrence"] = container_occurrence
                if occurrence is not None:
                    source["member_occurrence"] = occurrence
                self._metadata_claims.append((member, literal, source))

    def _interpret_payload(self, payload, *, transport_ended, stream=False):
        self._view["model"] = self._label(payload.get("model"), "/model") or ""
        has_error = self.phase == "response" and payload.get("error") is not None
        if has_error and not stream and "output" not in payload and payload.get("object") != "response":
            self._view["format"] = "error_json"
        self._tools(payload.get("tools", []), "/tools")
        instructions = self._view["items"] if self.phase == "request" else self._view["context"]
        self._instructions(payload.get("instructions"), instructions)
        if payload.get("previous_response_id") is not None:
            self._reference("response", payload["previous_response_id"], "/previous_response_id", instructions)
        if payload.get("conversation") is not None:
            conversation = payload["conversation"]
            self._reference(
                "conversation", conversation.get("id") if isinstance(conversation, dict) else conversation,
                "/conversation/id" if isinstance(conversation, dict) else "/conversation", instructions,
            )
        if self.phase == "response":
            self._provider(payload, transport_ended=transport_ended and not has_error)
        self._messages(payload.get("input" if self.phase == "request" else "output", []),
                       "/input" if self.phase == "request" else "/output", self._view["items"])
        if has_error:
            self._error(payload["error"], "/error", self._view["items"])
        self._match_outputs()
        if self._matching_limited:
            for item in self._view["items"] + self._view["context"]:
                if item["kind"] == "tool_output" and item["match"]["status"] == "matched":
                    item["match"] = {"status": "unresolved", "item_id": None}
                    item["tool"] = None
                    self._diagnostic(
                        "limited_match_context", "Limited history cannot establish a unique call-ID match.",
                        item["source"]["json_pointer"], severity="informational", partial=False, source=item["source"],
                    )
        self._seen_item_ids.clear()

    def _report_json_prefix(self, pointer, transport_ended):
        self._inventory_unknown = True
        if transport_ended:
            self._view["status"] = "failed"
            self._diagnostic("malformed_json", "Transport ended with incomplete or invalid JSON.", pointer)
        else:
            self._diagnostic("incomplete_json", "The retained prefix does not contain complete JSON.", pointer)

    def _recover_limited_json(self, text, limit, *, stream=False, transport_ended=False):
        def report(code, pointer):
            if self.phase == "request" and pointer in {"/input", "/instructions"}:
                self._matching_limited = True
            self._diagnostic_limit_once(code, "JSON interpretation reached a structural resource limit.", pointer)

        recovery = JsonRecovery(text, self.limits, _JSON_DECODER, report)
        payload = recovery.payload(stream=stream)
        if limit not in self._omission_codes:
            report(limit, "")
        if not recovery.complete:
            pointer = recovery.failure_pointer or ""
            if stream:
                self._diagnostic("malformed_sse_event", "Completed SSE data is not valid supported JSON.", pointer)
            else:
                self._report_json_prefix(pointer, transport_ended)
        return payload

    def _diagnostic_limit_once(self, code, message, pointer):
        if code not in self._omission_codes:
            self._omission_codes.add(code)
            self._limited(code, message, pointer)

    def _structural_omission(self, section):
        self._omissions[section] = self._omissions.get(section, 0) + 1
        if section == "items":
            self._matching_limited = True

    def _scan_limits(self, text):
        depth = nodes = scalar_chars = 0
        quoted = escaped = numeric = False
        for index, char in enumerate(text):
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
                    if _MEMBER_SEPARATOR.match(text, index + 1) is None:
                        nodes += 1
                        if nodes > self.limits["max_json_nodes"]:
                            return "json_node_limit"
                continue
            if char == '"':
                quoted = True
                scalar_chars = 0
            elif char in "{[":
                depth += 1
                nodes += 1
                scalar_chars = 0
                if depth > self.limits["max_depth"]:
                    return "nesting_limit"
            elif char in "}]":
                depth -= 1
                scalar_chars = 0
            elif char in ",:" or char.isspace():
                scalar_chars = 0
            else:
                if not scalar_chars:
                    nodes += 1
                    numeric = char in "-0123456789"
                scalar_chars += 1
                if numeric and scalar_chars > self.limits["max_number_chars"]:
                    return "number_limit"
            if nodes > self.limits["max_json_nodes"]:
                return "json_node_limit"
        return None

    def _instructions(self, value, target, pointer="/instructions"):
        if isinstance(value, str):
            if not self._can_item(pointer):
                return
            item = self._item("instruction", {}, pointer, target)
            item["content"] = self._content(value, pointer)
            target.append(item)
        elif isinstance(value, list):
            self._messages(value, pointer, target, instruction=True)
        elif value is not None:
            self._diagnostic("malformed_instructions", "Instructions must be text, input items, or null.",
                             pointer)

    def _forget_item(self, item):
        self._content_parts -= len(item.get("content", []))
        self._seen_item_ids.discard(item["id"])

    def _replace_context(self, value, pointer, id_prefix):
        context = self._view["context"]
        for item in context:
            self._forget_item(item)
        context.clear()
        previous_prefix, self._id_prefix = self._id_prefix, id_prefix
        try:
            self._instructions(value, context, pointer)
        finally:
            self._id_prefix = previous_prefix

    def _replace_content(self, item, value, pointer):
        self._content_parts -= len(item["content"])
        item["content"] = self._content(value, pointer)

    def _refresh_item_state(self):
        items = self._view["items"] + self._view["context"]
        self._seen_item_ids = {item["id"] for item in items}
        self._content_parts = sum(len(item.get("content", [])) for item in items)

    def _messages(self, values, pointer, target, instruction=False):
        if isinstance(values, str) and pointer == "/input":
            if not self._can_item(pointer):
                return
            item = self._item("message", {}, pointer, target)
            item["content"] = self._content(values, pointer)
            target.append(item)
            return
        if not isinstance(values, list):
            self._inventory_unknown = True
            self._diagnostic("malformed_items", "Selected items must be an array.", pointer)
            return
        for index, value in enumerate(values):
            item_pointer = pointer + "/" + str(index)
            if value is OMITTED:
                self._structural_omission("items")
            elif isinstance(value, dict) and value.get("type") == "additional_tools":
                self._tools(value.get("tools"), item_pointer + "/tools")
            elif self._can_item(item_pointer):
                self._append_item(value, item_pointer, target, instruction)

    def _append_item(self, value, pointer, target, instruction=False):
        if not isinstance(value, dict):
            self._diagnostic("malformed_item", "Selected item must be an object.", pointer)
            target.append(self._item("unrepresented", {}, pointer, target) | {"disposition": "unsupported"})
            return
        item_type = value.get("type")
        if not isinstance(item_type, (str, type(None))):
            self._diagnostic("malformed_item", "Item type must be a string.", pointer + "/type")
            target.append(self._item("unrepresented", value, pointer, target) | {"disposition": "unsupported"})
            return
        if item_type == "agent_message":
            target.append(self._agent_message(value, pointer, target))
            return
        if item_type == "item_reference":
            self._reference("item", value.get("id"), pointer, target)
            return
        if item_type == "reasoning":
            item = self._item("reasoning", value, pointer, target)
            item["content"] = []
            for key in ("summary", "content"):
                if value.get(key) is not None:
                    item["content"].extend(self._content(value[key], pointer + "/" + key))
            if value.get("encrypted_content") is not None:
                location = pointer + "/encrypted_content"
                if self._can_part(location):
                    item["content"].append({
                        "kind": "opaque", "native_type": "encrypted_reasoning",
                        "value": value["encrypted_content"], "disposition": "opaque",
                        "source": self._source(location),
                    })
            target.append(item)
            return
        if item_type in {"function_call", "custom_tool_call"}:
            target.append(self._tool_call(value, pointer, target, instruction))
            return
        if item_type in {"function_call_output", "custom_tool_call_output"}:
            item = self._item("tool_output", value, pointer, target)
            literal = value.get("output")
            if "output" not in value and value.get("error") is None:
                self._diagnostic("missing_tool_output", "A reported tool output has no supplied value.", pointer + "/output")
            item.update({
                "call_id": self._label(value.get("call_id"), pointer + "/call_id"), "tool": None,
                "output": {"format": "literal" if isinstance(value.get("output"), str) else "json",
                           "literal": literal,
                           "value": None if isinstance(literal, str) else literal,
                           "availability": "supplied" if "output" in value else "unavailable"},
                "match": {"status": "unresolved", "item_id": None},
            })
            if "output" in value:
                item["output"]["source"] = self._source(pointer + "/output") | {"carrier": "body"}
            if value.get("error") is not None:
                item["tool_error"] = {"value": value["error"],
                                      "source": self._source(pointer + "/error") | {"carrier": "body"}}
            target.append(item)
            return
        if item_type not in {None, "message"} or (item_type is None and "content" not in value):
            self._diagnostic("unsupported_item", "Item content is outside the represented Responses scope.",
                             pointer, severity="informational")
            target.append(self._item("unrepresented", value, pointer, target) | {
                "native_type": self._label(item_type, pointer + "/type"),
                "disposition": "unsupported",
            })
            return
        item = self._item("instruction" if instruction else "message", value, pointer, target)
        item["speaker"] = self._speaker(value, pointer)
        item["content"] = self._content(value.get("content"), pointer + "/content")
        target.append(item)

    def _agent_message(self, value, pointer, target):
        item = self._item("agent_message", value, pointer, target)
        item["native_type"] = "agent_message"
        item["claim_sources"] = {}
        for field in ("id", "author", "recipient", "author_thread_id", "recipient_thread_id"):
            if field != "id" and (field in value or field in {"author", "recipient"}):
                item[field] = self._label(value.get(field), f"{pointer}/{field}")
            if field in value:
                item["claim_sources"][field] = self._source(f"{pointer}/{field}") | {"carrier": "body"}
        item["content"] = []
        parts = value.get("content")
        if not isinstance(parts, list):
            self._diagnostic("malformed_content", "Agent message content must be an array.", pointer + "/content")
            item["content_complete"] = False
            return item

        for index, part in enumerate(parts):
            location = f"{pointer}/content/{index}"
            if not self._can_part(location):
                continue
            native_type = part.get("type") if isinstance(part, dict) else None
            if native_type == "input_text" and isinstance(part.get("text"), str):
                selected = {"kind": "text", "native_type": native_type, "text": part["text"],
                            "source": self._source(location)}
            elif native_type == "encrypted_content" and isinstance(part.get("encrypted_content"), str):
                selected = {"kind": "opaque", "native_type": native_type, "value": part["encrypted_content"],
                            "disposition": "opaque", "source": self._source(location + "/encrypted_content")}
            else:
                self._diagnostic("unsupported_content", "Agent message part is outside the represented scope.", location)
                selected = {"kind": "unrepresented", "source": self._source(location), "disposition": "unsupported"}
            item["content"].append(selected)
        item["content_complete"] = len(parts) == len(item["content"]) and all(
            part["kind"] != "unrepresented" for part in item["content"]
        )
        return item

    def _reference(self, kind, reference_id, pointer, target):
        if not self._can_item(pointer):
            return
        item = self._item("reference", {"id": reference_id} if kind == "item" else {}, pointer, target)
        reference_id = self._label(reference_id, pointer)
        item.update({
            "reference": {"type": kind, "id": reference_id}, "availability": "unavailable",
            "disposition": "reference_only",
        })
        target.append(item)
        self._diagnostic("unavailable_reference", "Referenced provider history is not present in this capture.",
                         pointer, severity="informational", partial=False)

    def _error(self, value, pointer, target):
        if not isinstance(value, dict):
            self._diagnostic("malformed_error", "Provider error envelope must contain an error object.", pointer)
            value = {"message": value}
        error = {}
        for key in ("type", "code", "message", "param"):
            if key in value:
                error[key] = value[key]
        if ("code" in value and value["code"] is not None
                and (isinstance(value["code"], bool) or not isinstance(value["code"], (str, int, Decimal)))):
            self._diagnostic(
                "malformed_error_code", "Provider error code has an unexpected JSON type.", pointer + "/code",
            )
        if "message" in value and not isinstance(value["message"], str):
            self._diagnostic("malformed_error_message", "Provider error message is not a string.", pointer + "/message")
        provider = self._view["provider"]
        provider.update({"status": "failed", "error": copy.deepcopy(error)})
        provider["sources"].update({"status": self._source(pointer), "error": self._source(pointer)})
        if not self._can_item(pointer):
            return
        item = self._item("error", {}, pointer, target)
        item["error"] = error
        target.append(item)

    def _tool_call(self, value, pointer, target, instruction):
        custom = value["type"] == "custom_tool_call"
        field = "input" if custom else "arguments"
        item = self._item("tool_call", value, pointer, target)
        supplied = field in value
        input_pointer = pointer + "/" + field
        input_status = "complete" if input_pointer in self._complete_inputs else item["status"]
        namespace = self._label(value.get("namespace"), pointer + "/namespace")
        namespace_unusable = value.get("namespace") is not None and (not namespace or not namespace.strip())
        item.update({
            "provenance": "history" if self.phase == "request" or instruction else "proposed",
            "call_id": self._label(value.get("call_id"), pointer + "/call_id"),
            "tool": {"type": "custom" if custom else "function",
                     "name": self._label(value.get("name"), pointer + "/name"),
                     "namespace": namespace},
            "timestamps": self._timestamps(value, pointer),
            "input": self._tool_input(value.get(field), input_pointer, input_status, custom=custom, supplied=supplied),
        })
        if namespace_unusable:
            item["tool"]["namespace_unusable"] = True
        item["input"]["availability"] = "supplied" if supplied else "unavailable"
        if supplied:
            item["input"]["source"] = self._source(input_pointer) | {"carrier": "body"}
        if not isinstance(item["call_id"], str) or not item["call_id"]:
            self._diagnostic("missing_call_id", "Tool call has no usable call ID.", pointer + "/call_id")
        return item

    def _tool_input(self, value, pointer, status, *, custom, supplied):
        input_status = status
        argument_value = None
        if not custom and input_status == "complete" and supplied:
            try:
                limit = self._scan_limits(value) if isinstance(value, str) else None
                if limit:
                    self._limited(limit, "Function arguments reached a structural resource limit.", pointer)
                    input_status = "limited"
                else:
                    argument_value = _LITERAL_DECODER.decode(value)
            except (ValueError, TypeError, RecursionError):
                input_status = "malformed"
                self._diagnostic("malformed_function_arguments", "Completed function arguments are not valid JSON.",
                                 pointer)
        return {"format": "literal" if custom else "json", "literal": value,
                "value": argument_value, "status": input_status}

    def _tools(self, values, pointer, namespace=None, namespace_pointers=(), *, namespace_unusable=False):
        if not isinstance(values, list):
            self._inventory_unknown = True
            self._diagnostic("malformed_tool_definition", "Tool list must be an array.", pointer)
            return
        for index, value in enumerate(values):
            tool_pointer = pointer + "/" + str(index)
            if value is OMITTED:
                self._structural_omission("tools")
                continue
            if len(self._view["tools"]) >= self.limits["max_tools"]:
                self._omit(
                    "tools", "tool_limit", "Tool definitions reached their item limit.", tool_pointer,
                    count=len(values) - index,
                )
                break
            if not isinstance(value, dict) or not isinstance(value.get("type"), str):
                self._diagnostic("malformed_tool_definition", "Tool definition must declare a string type.",
                                 tool_pointer)
                self._view["tools"].append({
                    "id": "json:" + tool_pointer, "type": None, "disposition": "unsupported",
                    "source": self._source(tool_pointer),
                })
                continue
            tool_type = self._label(value["type"], tool_pointer + "/type")

            source = self._source(tool_pointer)
            if namespace_pointers:
                source["namespace_pointers"] = list(namespace_pointers)
            declared_namespace = self._label(value.get("namespace", namespace), tool_pointer + "/namespace")
            supplied_namespace = value.get("namespace", namespace)
            invalid_namespace = supplied_namespace is not None and (
                not declared_namespace or not declared_namespace.strip()
            )
            tool = {
                "id": "json:" + tool_pointer,
                "type": tool_type, "name": self._label(value.get("name"), tool_pointer + "/name"),
                "namespace": declared_namespace,
                "description": value.get("description"),
                "input_schema": copy.deepcopy(value.get("parameters")),
                "custom_format": copy.deepcopy(value.get("format")), "source": source,
                "disposition": "represented" if tool_type in {"function", "custom", "namespace"} else "unsupported",
            }
            if namespace_unusable or invalid_namespace:
                tool["namespace_unusable"] = True
            if namespace_pointers and declared_namespace != namespace:
                tool["namespace_unusable"] = True
                self._diagnostic(
                    "conflicting_tool_namespace", "Tool namespace disagrees with its containing declaration.",
                    tool_pointer + "/namespace",
                )
            if "strict" in value:
                if value["strict"] is None or isinstance(value["strict"], bool):
                    tool["strict"] = value["strict"]
                else:
                    self._diagnostic("malformed_tool_strict", "Tool strict flag must be a boolean or null.",
                                     tool_pointer + "/strict")
            if tool["description"] is not None and not isinstance(tool["description"], str):
                tool["description"] = self._label(tool["description"], tool_pointer + "/description")
            if (tool["input_schema"] is not None
                    and not isinstance(tool["input_schema"], (dict, bool))):
                self._diagnostic(
                    "malformed_tool_schema", "Function parameters are not a JSON schema object or boolean.",
                    tool_pointer + "/parameters",
                )
            self._view["tools"].append(tool)
            if tool_type not in {"function", "custom", "namespace"}:
                self._diagnostic("unsupported_tool_definition", "Tool definition is outside the represented scope.",
                                 tool_pointer, severity="informational")
            if tool_type == "namespace":
                self._tools(value.get("tools", []), tool_pointer + "/tools", tool["name"],
                            namespace_pointers + (tool_pointer,),
                            namespace_unusable=not tool["name"] or not tool["name"].strip())

    def _match_outputs(self):
        calls = {}
        for item in self._view["items"] + self._view["context"]:
            if (self.phase == "request" and item["kind"] == "tool_call" and item["provenance"] == "history"
                    and isinstance(item["call_id"], str) and item["call_id"]):
                calls.setdefault(item["call_id"], []).append(item)
        for item in self._view["items"] + self._view["context"]:
            if item["kind"] != "tool_output":
                continue
            call_id = item["call_id"]
            source = item["source"]
            pointer = source["json_pointer"]
            if not isinstance(call_id, str) or not call_id:
                pointer += "/call_id"
                self._diagnostic("missing_call_id", "Tool output has no usable call ID.", pointer,
                                 source=source | {"json_pointer": pointer})
                continue
            matches = calls.get(call_id, [])
            if len(matches) == 1 and not self._matching_limited:
                item["match"] = {"status": "matched", "item_id": matches[0]["id"]}
                item["tool"] = copy.deepcopy(matches[0]["tool"])
            elif len(matches) > 1:
                item["match"]["status"] = "ambiguous"
                self._diagnostic("ambiguous_call_id", "Multiple captured historical calls share this call ID.",
                                 pointer, severity="informational", partial=False, source=source)
            elif self._matching_limited:
                self._diagnostic("limited_match_context", "Limited history cannot establish a unique call-ID match.",
                                 pointer, severity="informational", partial=False, source=source)
            else:
                self._diagnostic("unresolved_call_id", "No captured historical call has this exact call ID.",
                                 pointer, severity="informational", partial=False, source=source)

    def _diagnostic(self, code, message, pointer, severity="warning", partial=True, source=None):
        if partial:
            self._partial = True
        if self._diagnostic_limited:
            self._diagnostics_omitted += 1
            return
        if len(self._view["diagnostics"]) >= self.limits["max_diagnostics"]:
            self._diagnostic_limited = True
            self._diagnostics_omitted += 2
            if self._view["status"] in {"complete", "partial"}:
                self._view["status"] = "limited"
            self._view["diagnostics"][-1] = {
                "code": "diagnostic_limit", "message": "Additional interpretation diagnostics were omitted.",
                "severity": "warning", "source": copy.deepcopy(source) if source is not None else self._source(pointer),
            }
            return
        self._view["diagnostics"].append({
            "code": code, "message": message, "severity": severity,
            "source": copy.deepcopy(source) if source is not None else self._source(pointer),
        })
        if partial and self._view["status"] == "complete":
            self._view["status"] = "partial"

    def _limited(self, code, message, pointer, source=None):
        self._inventory_unknown = True
        self._view["status"] = "limited"
        self._diagnostic(code, message, pointer, partial=False, source=source)

    def _omit(self, section, code, message, pointer, *, count=1):
        self._omissions[section] = self._omissions.get(section, 0) + count
        self._diagnostic_limit_once(code, message, pointer)

    def _can_item(self, pointer):
        if len(self._view["items"]) + len(self._view["context"]) >= self.limits["max_items"]:
            self._matching_limited = True
            self._omit("items", "item_limit", "Selected content reached its item limit.", pointer)
            return False
        return True

    def _can_part(self, pointer):
        if self._content_parts >= self.limits["max_content_parts"]:
            self._omit("parts", "content_part_limit", "Selected content reached its part limit.", pointer)
            return False
        self._content_parts += 1
        return True

    def snapshot(self) -> dict:
        view = copy.deepcopy(self._view)
        items = view["context"] + view["items"]
        parts = [part for item in items for part in item.get("content", [])]
        counts = {}
        unknown = self._inventory_unknown or view["status"] in {"queued", "unavailable", "unsupported", "failed"}
        for section, values in (("items", items), ("parts", parts), ("tools", view["tools"])):
            dispositions = Counter(value.get("disposition", "represented") for value in values)
            omitted = self._omissions.get(section, 0)
            accounted = len(values) + omitted
            counts[section] = {
                "encountered": None if unknown else accounted,
                "accounted": accounted,
                **dict.fromkeys(("represented", "reference_only", "opaque", "unsupported"), 0),
                **dispositions,
                "omitted": omitted,
            }
        view["coverage"] = {
            "scope": "selected_content", "inventory": "unknown" if unknown else "known", "counts": counts,
            "limits": dict(self.limits), "diagnostics_limited": self._diagnostic_limited,
            "diagnostics_omitted": self._diagnostics_omitted,
        }
        if view["format"] == "responses_sse":
            view["coverage"]["trace_limited"] = bool(self._sse_trace_omissions)
            view["coverage"]["contributors_omitted"] = self._sse_trace_omissions
            if "events" in self._omissions:
                view["coverage"]["events_omitted"] = self._omissions["events"]
        return view

    def _source(self, pointer, *, envelope=False):
        if not envelope and "event_index" not in self._source_context:
            ancestor = pointer
            while ancestor:
                if ancestor in self._body_sources:
                    source = self._body_sources[ancestor]
                    return source | {"json_pointer": source["json_pointer"] + pointer[len(ancestor):]}
                ancestor = ancestor.rpartition("/")[0]
        return {"json_pointer": pointer, **self._source_context}

    def _item(self, kind, value, pointer, target):
        status = self._item_status(value.get("status", "completed"), pointer + "/status")
        if self._finished and status == "in_progress":
            self._diagnostic("incomplete_item", "Capture ended with an in-progress item.", pointer,
                             severity="informational")
        supplied_id = self._label(value.get("id"), pointer + "/id")
        generated_id = (self._id_prefix + pointer if self._id_prefix is not None
                        else "sse:" + str(self._source_context["event_index"]) + ":" + pointer
                        if "event_index" in self._source_context else "json:" + pointer)
        if supplied_id and supplied_id in self._seen_item_ids:
            self._diagnostic("duplicate_item_id", "The provider item ID is duplicated.", pointer + "/id")
        if supplied_id:
            self._seen_item_ids.add(supplied_id)
        return {
            "id": generated_id,
            "provider_item_id": supplied_id,
            "kind": kind, "order": len(target),
            "status": status,
            "source": self._source(pointer), "speaker": None,
        }

    def _speaker(self, value, pointer):
        result = {"role": self._label(value.get("role"), pointer + "/role"),
                  "name": self._label(value.get("name"), pointer + "/name"),
                  "id": self._label(value.get("speaker_id"), pointer + "/speaker_id")}
        for label in ("channel", "phase"):
            if label in value:
                result[label] = self._label(value[label], pointer + "/" + label)
        return result

    def _label(self, value, pointer):
        if value is None:
            return None
        if not isinstance(value, str):
            self._diagnostic("malformed_label", "Payload label must be a string or null.", pointer)
            return None
        if not value:
            return None
        if len(value) > 512:
            if pointer.endswith("/call_id"):
                self._matching_limited = True
            self._limited("identity_limit", "Oversized payload label was omitted rather than shortened.", pointer)
            return None
        if "\x00" in value or any(0xD800 <= ord(character) <= 0xDFFF for character in value):
            self._diagnostic("invalid_label", "Payload label contains characters unavailable for matching.", pointer)
            return None
        return value

    def _item_status(self, value, pointer):
        if not isinstance(value, str):
            self._diagnostic("malformed_item_status", "Item status must be a string.", pointer)
            return "unknown"
        if value in {"completed", "complete"}:
            return "complete"
        if value in {"in_progress", "incomplete", "failed"}:
            return value
        self._diagnostic("unsupported_item_status", "Item status is not recognized.", pointer, severity="informational")
        return "unknown"

    def _timestamps(self, value, pointer):
        return [
            {
                "value": value[field], "clock": "provider", "units": "unix_seconds",
                "source": self._source(pointer + "/" + field) | {"carrier": "body"},
            }
            for field in ("created_at", "completed_at")
            if type(value.get(field)) in (int, float, Decimal) and value[field] >= 0
        ]

    def _provider(self, payload, pointer="", transport_ended=True):
        provider = self._view["provider"]
        sources = provider["sources"]
        provider["timestamps"] = self._timestamps(payload, pointer)
        if "id" in payload:
            provider["response_id"] = self._label(payload["id"], pointer + "/id")
            sources["response_id"] = self._source(pointer + "/id")
        if "status" in payload:
            status = payload["status"]
            status_pointer = pointer + "/status"
            if not isinstance(status, str):
                self._diagnostic("malformed_provider_status", "Provider outcome must be a string.", status_pointer)
            elif status in {"completed", "incomplete", "failed", "cancelled", "in_progress", "queued"}:
                provider["status"] = "in_progress" if status == "queued" else status
                sources["status"] = self._source(status_pointer)
            else:
                self._diagnostic("unsupported_provider_status", "Provider outcome is not recognized.", status_pointer,
                                 severity="informational")
        if transport_ended and provider["status"] in {"unknown", "in_progress"}:
            self._diagnostic("missing_protocol_completion", "Transport ended without a terminal provider outcome.",
                             pointer + "/status", severity="informational")
        details = payload.get("incomplete_details")
        if isinstance(details, dict) and "reason" in details:
            reason_pointer = pointer + "/incomplete_details/reason"
            provider["incomplete_reason"] = details["reason"]
            sources["incomplete_reason"] = self._source(reason_pointer)
            if details["reason"] is not None and not isinstance(details["reason"], str):
                self._diagnostic("malformed_incomplete_reason", "Provider incomplete reason must be a string or null.",
                                 reason_pointer)
        elif details is not None and not isinstance(details, dict):
            self._diagnostic("malformed_incomplete_details", "Provider incomplete details must be an object or null.",
                             pointer + "/incomplete_details")

    def _content(self, value, pointer):
        if isinstance(value, str):
            if not self._can_part(pointer):
                return []
            return [{"kind": "text", "text": value, "source": self._source(pointer)}]
        if not isinstance(value, list):
            if not self._can_part(pointer):
                return []
            self._diagnostic("malformed_content", "Message content must be text or content parts.", pointer)
            return [{"kind": "unrepresented", "text": "Content cannot be represented.",
                     "source": self._source(pointer), "disposition": "unsupported"}]
        result = []
        for index, part in enumerate(value):
            part_pointer = pointer + "/" + str(index)
            if part is OMITTED:
                self._structural_omission("parts")
            elif self._can_part(part_pointer):
                result.append(self._content_part(part, part_pointer))
        return result

    def _content_part(self, part, pointer):
        source = self._source(pointer)
        if not isinstance(part, dict):
            self._diagnostic("malformed_content", "Content part must be an object.", pointer)
            return {"kind": "unrepresented", "source": source, "disposition": "unsupported"}
        part_type = self._label(part.get("type"), pointer + "/type")
        if part_type in _OPAQUE_TYPES:
            return {
                "kind": "opaque", "native_type": part_type, "source": source, "disposition": "opaque",
                "reference": {key: value for key, value in part.items() if key in _OPAQUE_FIELDS},
            }
        if part_type not in TEXT_PART_TYPES:
            self._diagnostic("unsupported_content", "Content part is outside the represented scope.",
                             pointer, severity="informational")
            return {
                "kind": "unrepresented", "native_type": part_type, "source": source,
                "disposition": "unsupported",
            }
        refusal = part_type == "refusal"
        text = part.get("refusal" if refusal else "text")
        if not isinstance(text, str):
            self._diagnostic("malformed_content", "Content text must be a string.", pointer)
            return {
                "kind": "unrepresented", "native_type": part_type, "source": source,
                "disposition": "unsupported",
            }
        return {"kind": "refusal" if refusal else "text", "native_type": part_type, "text": text, "source": source}
