"""Assemble bounded Responses SSE before applying the shared typed interpretation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .bounded_json import OMITTED
from .review_parser import _json

_LINE_END = re.compile(rb"\r\n|\r|\n")
_EVENT_TYPE = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_LIFECYCLE = {
    "response.created": "in_progress",
    "response.queued": "in_progress",
    "response.in_progress": "in_progress",
    "response.completed": "completed",
    "response.failed": "failed",
    "response.incomplete": "incomplete",
    "response.cancelled": "cancelled",
}
_CALLS = {"function_call", "custom_tool_call"}
_CONTEXT = {
    "id", "model", "status", "error", "incomplete_details", "created_at", "completed_at",
    "instructions", "tools", "previous_response_id", "conversation",
}
_PART_EVENTS = {
    "response.content_part": ("message", "content", "content_index"),
    "response.reasoning_summary_part": ("reasoning", "summary", "summary_index"),
}
_TEXT_EVENTS = {
    "response.output_text": ("message", "content", "content_index", "output_text", "text"),
    "response.refusal": ("message", "content", "content_index", "refusal", "refusal"),
    "response.reasoning_summary_text": ("reasoning", "summary", "summary_index", "summary_text", "text"),
    "response.reasoning_text": ("reasoning", "content", "content_index", "reasoning_text", "text"),
}
_INPUT_EVENTS = {
    "response.function_call_arguments": ("function_call", "arguments"),
    "response.custom_tool_call_input": ("custom_tool_call", "input"),
}


def _pointer(key):
    return "/" + key.replace("~", "~0").replace("/", "~1")


@dataclass
class _Location:
    primary: dict
    contributors: list[dict] = field(default_factory=list)
    omitted: int = 0

    def source(self):
        if not self.contributors and not self.omitted:
            return self.primary
        return self.primary | {
            "contributors": self.contributors,
            "trace_limited": bool(self.omitted),
            "contributors_omitted": self.omitted,
        }


@dataclass(eq=False)
class _OutputItem:
    value: dict = field(default_factory=dict)
    index: int | None = None
    location: _Location | None = None
    fields: dict[str, _Location] = field(default_factory=dict)
    parts: dict[str, dict[int, object]] = field(default_factory=dict)
    locations: dict[tuple[str, int], _Location] = field(default_factory=dict)
    done_parts: set[tuple[str, int]] = field(default_factory=set)
    done_input: bool = False
    finished: bool = False


class ResponsesStream:
    def __init__(self, parser):
        self.parser = parser
        self.context = {}
        self.items = []
        self.by_item = {}
        self.ambiguous_agent_message_ids = set()
        self.by_call: dict[str, set[_OutputItem]] = {}
        self.by_index = {}
        self.event_index = 0
        self.contributors = 0
        self.contributors_omitted = 0
        self.terminal = False
        self.recognized = False
        self.other_provider = None

    def finish(self, body, *, transport_ended):
        parser = self.parser
        parser._view["format"] = "responses_sse"
        if parser._view["status"] == "queued":
            parser._view["status"] = "complete"
        if not body and transport_ended:
            parser._view["status"] = "unavailable"
            parser._diagnostic("empty_payload", "No payload content was captured.", "", partial=False)
            return
        original_source = parser._source_context
        try:
            self._frames(body)
            if self.other_provider and not self.recognized and parser._view["status"] != "limited":
                parser._view["status"] = "unsupported"
                parser._diagnostic("unsupported_format", "SSE uses an unsupported provider format.", "",
                                   partial=False, source=self.other_provider)
                return
            if transport_ended and not self.terminal:
                parser._diagnostic("missing_protocol_completion", "Transport ended without a terminal provider event.",
                                   "", severity="informational")
            payload = self.context | {"output": self._output()}
            parser._id_prefix = "sse:"
            parser._interpret_payload(payload, transport_ended=False, stream=True)
            parser._sse_trace_omissions = self.contributors_omitted
        finally:
            parser._source_context = original_source

    def _frames(self, body):
        parser = self.parser
        base_source = parser._source_context
        frame = []
        has_data = False
        start = 3 if body.startswith(b"\xef\xbb\xbf") else 0
        for line_end in _LINE_END.finditer(body, start):
            line = body[start:line_end.start()]
            start = line_end.end()
            if line:
                if line.startswith((b"data:", b"event:")) or line in (b"data", b"event"):
                    frame.append(line)
                    has_data |= line.startswith(b"data")
                continue
            if has_data:
                parser._source_context = base_source | {"event_index": self.event_index}
                self.event_index += 1
                if self.event_index > parser.limits["max_sse_events"]:
                    parser._omit("events", "sse_event_limit", "Further SSE events were omitted at the event limit.", "")
                else:
                    self._dispatch(frame)
            frame.clear()
            has_data = False
        parser._source_context = base_source
        if frame or (start < len(body) and not body[start:].startswith(b":")):
            parser._inventory_unknown = True
            parser._diagnostic("incomplete_sse_frame", "Capture ended before an SSE frame delimiter.", "",
                               severity="informational", source=base_source | {
                                   "json_pointer": "", "event_index": self.event_index,
                               })

    def _dispatch(self, frame):
        parser = self.parser
        name = ""
        data = []
        try:
            for line in frame:
                key, _, content = line.partition(b":")
                text = content.removeprefix(b" ").decode("utf-8")
                if key == b"event":
                    name = text
                else:
                    data.append(text)
        except UnicodeDecodeError:
            self._malformed("Completed SSE frame is not valid UTF-8.", "")
            return
        if _EVENT_TYPE.fullmatch(name):
            parser._source_context["event_type"] = name
        text = "\n".join(data)
        if text.strip() == "[DONE]":
            return
        limit = parser._scan_limits(text)
        if limit:
            payload = parser._recover_limited_json(text, limit, stream=True)
            kind = payload.get("type", name)
            if not isinstance(kind, str) or kind not in _LIFECYCLE or not isinstance(payload.get("response"), dict):
                parser._omit("events", limit, "SSE event JSON reached a structural resource limit.", "")
                return
        else:
            try:
                payload = _json(text)
            except (ValueError, RecursionError):
                self._malformed("Completed SSE data is not valid supported JSON.", "")
                return
        if not isinstance(payload, dict):
            self._malformed("Completed SSE data must be an object.", "")
            return
        if not name and "type" not in payload and "choices" in payload:
            self.other_provider = parser._source("")
            return
        kind = payload.get("type", name)
        if not isinstance(kind, str) or not _EVENT_TYPE.fullmatch(kind):
            self._malformed("SSE event must declare a usable type.", "/type")
            return
        if name and name not in {kind, "message"}:
            self._malformed("SSE event name and JSON type disagree.", "/type")
            return
        parser._source_context["event_type"] = kind
        self.recognized |= kind.startswith("response.") or kind == "error"
        if kind in _LIFECYCLE:
            self._lifecycle(kind, payload)
        elif kind == "error":
            self.terminal = True
            if "error" in payload:
                self._set_context("error", payload["error"], "/error")
            else:
                self._set_context("error", {key: payload[key] for key in ("code", "message", "param")
                                            if key in payload}, "")
        else:
            family, _, operation = kind.rpartition(".")
            if operation not in {"added", "delta", "done"} or not self._item_event(family, operation, payload):
                parser._inventory_unknown = True
                parser._diagnostic("unsupported_sse_event", "SSE event is outside the represented Responses scope.", "",
                                   severity="informational")

    def _malformed(self, message, pointer):
        self.parser._inventory_unknown = True
        self.parser._diagnostic("malformed_sse_event", message, pointer)

    def _set_context(self, key, value, pointer):
        if key == "incomplete_details" and isinstance(value, dict):
            previous = self.context.get(key)
            self.context[key] = (previous if isinstance(previous, dict) else {}) | value
            for member in value:
                self.parser._body_sources["/" + key + _pointer(member)] = self.parser._source(pointer + _pointer(member))
        else:
            self.context[key] = value
        self.parser._body_sources["/" + key] = self.parser._source(pointer)

    def _lifecycle(self, kind, payload):
        response = payload.get("response")
        if not isinstance(response, dict):
            self._malformed("Response lifecycle event must contain a response object.", "/response")
            return
        outcome = _LIFECYCLE[kind]
        terminal = outcome != "in_progress"
        if "status" not in response and (terminal or "status" not in self.context):
            self._set_context("status", outcome, "/type" if "type" in payload else "")
        self.parser._capture_metadata(response, "/response")
        for key in response:
            if key in _CONTEXT:
                self._set_context(key, response[key], "/response/" + key)
        self.terminal |= terminal
        output = response.get("output", [])
        if not isinstance(output, list):
            self._malformed("Selected items must be an array.", "/response/output")
            return
        for index, value in enumerate(output):
            if value is OMITTED:
                self.parser._structural_omission("items")
            else:
                self._snapshot({"output_index": index, "item": value}, terminal, f"/response/output/{index}")

    def _item_event(self, family, operation, payload):
        done = operation == "done"
        if family == "response.output_item" and operation != "delta":
            self._snapshot(payload, done, "/item")
        elif family in _PART_EVENTS and operation != "delta":
            self._content_part(payload, _PART_EVENTS[family], done)
        elif family in _TEXT_EVENTS and operation != "added":
            self._text(payload, _TEXT_EVENTS[family], done)
        elif family in _INPUT_EVENTS and operation != "added":
            self._input(payload, _INPUT_EVENTS[family], done)
        else:
            return False
        return True

    def _locate(self, payload, value, pointer, expected=None, *, create=False):
        parser = self.parser
        index = payload.get("output_index")
        if "output_index" in payload and (type(index) is not int or index < 0):
            self._malformed("Stream output index must be a nonnegative integer.", "/output_index")
            return None
        labels = {}
        for key, member in (("item_id", "id"), ("call_id", "call_id")):
            outer = parser._label(payload.get(key), "/" + key)
            inner = parser._label(value.get(member), pointer + "/" + member)
            if (payload.get(key) is not None and outer is None) or (value.get(member) is not None and inner is None):
                parser._inventory_unknown = True
            if inner and outer and inner != outer:
                return self._conflict(pointer)
            labels[key] = inner or outer
        item_id, call_id = labels["item_id"], labels["call_id"]
        kind = value.get("type", expected)
        if kind is not None and not isinstance(kind, str):
            self._malformed("Stream item type must be a string.", pointer + "/type")
            return None
        by_item = self.by_item.get(item_id)
        by_index = self.by_index.get(index)
        if item_id in self.ambiguous_agent_message_ids:
            if index is None or kind != "agent_message":
                return self._conflict(pointer)
            by_item = None
        elif (
            kind == "agent_message" and by_item is not None and by_item.value.get("type") == kind
            and by_item.index is not None and index is not None and by_item.index != index
            and (by_index is None or by_index.value.get("id") in {None, item_id})
        ):
            # The reported ID may be reused by independent messages. A captured
            # output slot can identify each occurrence even when the ID cannot.
            self.ambiguous_agent_message_ids.add(item_id)
            by_item = None
        if by_item is not None and by_index is not None and by_item is not by_index:
            return self._conflict(pointer)
        item = by_item or by_index
        if kind is None and item is not None:
            kind = item.value.get("type")
        # Tool outputs refer to a call by ID. That reference does not bind the output itself.
        call_binding = call_id if kind is None or kind in _CALLS else None
        if item is None and call_binding in self.by_call:
            candidates = [
                candidate for candidate in self.by_call[call_binding]
                if (index is None or candidate.index in {None, index})
                and (item_id is None or candidate.value.get("id") in {None, item_id})
            ]
            if len(candidates) > 1:
                return self._conflict(pointer)
            if candidates:
                item = candidates[0]
        if item is None:
            if not create or (item_id is None and index is None and call_binding is None):
                parser._inventory_unknown = True
                parser._diagnostic("unbound_sse_item", "SSE event has no unambiguous output item binding.", pointer)
                return None
            item = _OutputItem()
            self.items.append(item)
        elif (
            item.index is not None and index is not None and item.index != index
            or item_id is not None and item.value.get("id") not in {None, item_id}
            or call_id is not None and item.value.get("call_id") not in {None, call_id}
            or kind is not None and item.value.get("type") not in {None, kind}
        ):
            return self._conflict(pointer)
        if index is not None:
            self.by_index[index] = item
            item.index = index
            parser._source_context["output_index"] = index
        if item_id is not None:
            if item_id not in self.ambiguous_agent_message_ids:
                self.by_item[item_id] = item
            if "id" not in item.value:
                self._set_field(item, "id", item_id, pointer + "/id" if value.get("id") else "/item_id")
        if call_id is not None and "call_id" not in item.value:
            self._set_field(item, "call_id", call_id, pointer + "/call_id" if value.get("call_id") else "/call_id")
        if kind is not None:
            item.value["type"] = kind
        if item.value.get("type") in _CALLS and item.value.get("call_id") is not None:
            self.by_call.setdefault(item.value["call_id"], set()).add(item)
        if item.location is None:
            item.location = _Location(parser._source(pointer))
        return item

    def _conflict(self, pointer):
        self.parser._inventory_unknown = True
        self.parser._diagnostic("conflicting_sse_binding", "SSE item, call, index, or part bindings disagree.", pointer)
        return None

    def _trace(self, location, pointer, *, replace=False):
        source = self.parser._source(pointer)
        if location is None:
            return _Location(source)
        if source["event_index"] != location.primary["event_index"]:
            if replace:
                source, location.primary = location.primary, source
            if len(location.contributors) < self.parser.limits["max_contributors_per_value"] and (
                self.contributors < self.parser.limits["max_contributors"]
            ):
                location.contributors.append(source)
                self.contributors += 1
            else:
                location.omitted += 1
                self.contributors_omitted += 1
        elif replace:
            location.primary = source
        return location

    def _snapshot(self, payload, done, pointer):
        value = payload.get("item")
        if not isinstance(value, dict):
            self._malformed("Output item event must contain an item object.", pointer)
            return
        item = self._locate(payload, value, pointer, create=True)
        if item is None or item.finished and not done:
            return
        item.location = self._trace(item.location, pointer, replace=done)
        for key, member in value.items():
            location = pointer + _pointer(key)
            if key in {"id", "call_id"} and (member is None or member != item.value.get(key)):
                continue
            if key == "type" and member is None:
                continue
            if key in {"content", "summary"}:
                if isinstance(member, list):
                    for index, part in enumerate(member):
                        if part is OMITTED:
                            self.parser._structural_omission("parts")
                        else:
                            self._merge_part(item, key, index, part, f"{location}/{index}", done)
                    item.value.pop(key, None)
                    item.parts.setdefault(key, {})
                elif isinstance(member, str) and item.value.get("type") != "agent_message":
                    item.parts.pop(key, None)
                    self._set_field(item, key, member, location)
                else:
                    self._malformed("Output item content or summary must be text or an array.", location)
            elif key not in {"arguments", "input"} or done or not item.done_input:
                self._set_field(item, key, member, location)
        if done or item.value.get("status") in ("completed", "complete", "incomplete", "failed"):
            item.finished = True
            if "status" not in value:
                self._set_field(item, "status", "completed", pointer)
        elif "status" not in item.value:
            self._set_field(item, "status", "in_progress", pointer)

    def _set_field(self, item, key, value, pointer, *, replace=True):
        item.value[key] = value
        item.fields[key] = self._trace(item.fields.get(key), pointer, replace=replace)

    def _set_part(self, item, collection, index, value, pointer, done, *, replace=True):
        key = (collection, index)
        if key in item.done_parts and not done:
            return
        item.parts.setdefault(collection, {})[index] = value
        item.locations[key] = self._trace(item.locations.get(key), pointer, replace=replace)
        if done:
            item.done_parts.add(key)

    def _part_index(self, payload, key):
        index = payload.get(key, 0)
        if type(index) is not int or index < 0:
            self._malformed("Stream part index must be a nonnegative integer.", "/" + key)
            return None
        return index

    def _content_part(self, payload, fields, done):
        kind, collection, index_key = fields
        index = self._part_index(payload, index_key)
        if index is None:
            return
        if "part" not in payload and not done:
            self._malformed("Added content part must include its value.", "/part")
            return
        item = self._locate(payload, {}, "/part", kind)
        if item is None or item.finished and not done:
            return
        if "part" in payload:
            self._merge_part(item, collection, index, payload["part"], "/part", done)
        elif index in item.parts.get(collection, {}):
            item.done_parts.add((collection, index))

    def _merge_part(self, item, collection, index, part, pointer, done):
        old = item.parts.get(collection, {}).get(index)
        replace = True
        if isinstance(old, dict):
            if not isinstance(part, dict) or ("type" in part and not isinstance(part["type"], str)):
                self._malformed("Output item part must be an object with a valid type.", pointer)
                return
            if old.get("type") and part.get("type") and old["type"] != part["type"]:
                self._conflict(pointer + "/type")
                return
            # The earlier event remains the primary source when the new part omits its literal.
            match old.get("type"):
                case "refusal":
                    literal = "refusal"
                case "encrypted_content":
                    literal = "encrypted_content"
                case _:
                    literal = "text"
            if isinstance(old.get(literal), str) and literal in part and not isinstance(part[literal], str):
                self._malformed("Output item part text must be a string.", pointer + "/" + literal)
                return
            replace = literal not in old or literal in part
            part = old | part
        self._set_part(item, collection, index, part, pointer, done, replace=replace)

    def _text(self, payload, fields, done):
        kind, collection, index_key, native_type, key = fields
        index = self._part_index(payload, index_key)
        field = key if done else "delta"
        if index is None or not self._string_value(payload, field, done):
            return
        item = self._locate(payload, {}, "/" + field, kind)
        if item is None or (item.finished or (collection, index) in item.done_parts) and not done:
            return
        old = item.parts.get(collection, {}).get(index, {"type": native_type})
        if not isinstance(old, dict) or old.get("type") != native_type or not isinstance(old.get(key, ""), str):
            self._conflict("/" + field)
            return
        if field in payload:
            value = payload[field] if done else old.get(key, "") + payload[field]
            self._set_part(item, collection, index, old | {key: value}, "/" + field, done, replace=done)
        elif key in old:
            item.done_parts.add((collection, index))

    def _input(self, payload, fields, done):
        kind, key = fields
        field = key if done else "delta"
        if not self._string_value(payload, field, done):
            return
        item = self._locate(payload, {}, "/" + field, kind)
        if item is None or (item.finished or item.done_input) and not done:
            return
        if field in payload:
            previous = item.value.get(key, "")
            if not done and not isinstance(previous, str):
                self._malformed("SSE delta cannot extend a non-string tool input.", "/" + field)
                return
            value = payload[field] if done else previous + payload[field]
            self._set_field(item, key, value, "/" + field, replace=done)
        item.done_input |= done

    def _string_value(self, payload, field, done):
        if (done and field not in payload) or isinstance(payload.get(field), str):
            return True
        self._malformed("SSE text and tool input values must be strings.", "/" + field)
        return False

    def _output(self):
        output = []
        parser = self.parser
        for index, item in enumerate(sorted(
            self.items, key=lambda item: (item.index is None, item.index if item.index is not None else 0),
        )):
            pointer = f"/output/{index}"
            source = item.location.source()
            parser._body_sources[pointer] = source
            for key, location in item.fields.items():
                parser._body_sources[pointer + _pointer(key)] = location.source()
            for collection, parts in item.parts.items():
                ordered = sorted(parts)
                item.value[collection] = [parts[part_index] for part_index in ordered]
                for position, part_index in enumerate(ordered):
                    location = item.locations[(collection, part_index)].source()
                    parser._body_sources[f"{pointer}/{collection}/{position}"] = location | {
                        "summary_index" if collection == "summary" else "content_index": part_index,
                    }
            if item.index is not None:
                parser._body_sources[pointer] = source | {"output_index": item.index}
            if item.done_input:
                field = "input" if item.value.get("type") == "custom_tool_call" else "arguments"
                if field in item.value:
                    parser._complete_inputs.add(pointer + "/" + field)
            if item.value.get("status") == "in_progress":
                item.value["status"] = "incomplete"
                parser._diagnostic("incomplete_item", "Capture ended with an in-progress item.", "",
                                   severity="informational", source=source)
            output.append(item.value)
        return output
