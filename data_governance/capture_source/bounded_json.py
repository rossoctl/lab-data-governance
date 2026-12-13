"""Recover complete Responses JSON fields and array entries after a structural limit."""

from __future__ import annotations

import re

_WHITESPACE = re.compile(r"[ \t\r\n]*")
_TOKEN = re.compile(r'"(?:[^"\\]++|\\[\s\S])*+"|[^ \t\r\n"{}\[\],:]+|[{}\[\],:]')
_CLOSERS = {"[": "]", "{": "}"}
_SELECTED_ARRAYS = {"input": "item", "output": "item", "instructions": "item", "tools": None}
_MESSAGE_FIELDS = {"type", "id", "status", "role", "name", "speaker_id", "channel", "phase", "content", "call_id"}
_RESPONSE_FIELDS = _SELECTED_ARRAYS.keys() | {
    "object", "id", "model", "status", "error", "incomplete_details", "client_metadata",
    "created_at", "completed_at", "previous_response_id", "conversation",
}
_EVENT_OBJECTS = {"response": "response", "item": "item", "part": "part"}
_EVENT_FIELDS = _EVENT_OBJECTS.keys() | {
    "type", "output_index", "item_id", "call_id", "content_index", "summary_index",
    "delta", "text", "refusal", "arguments", "input", "error", "code", "message", "param",
}
_SCOPE_FIELDS = {
    "root": _RESPONSE_FIELDS, "response": _RESPONSE_FIELDS, "event": _EVENT_FIELDS,
    "item": _MESSAGE_FIELDS, "part": {"type", "text", "refusal"},
}
# A relevant member name may be written entirely as Unicode escapes.
_MAX_FIELD_TOKEN = max(len(field) for fields in _SCOPE_FIELDS.values() for field in fields) * 6 + 2
TEXT_PART_TYPES = {
    "input_text", "output_text", "text", "refusal", "summary_text", "reasoning_text",
}
OMITTED = object()


class JsonRecovery:
    """Scan bounded wire text, decoding only values inside the shared budget."""

    def __init__(self, text, limits, decoder, limited):
        self.text = text
        self.limits = limits
        self.decoder = decoder
        self.limited = limited
        self.nodes = 0
        self.node_budget = limits["max_json_nodes"]

    def _token(self, start):
        return _TOKEN.match(self.text, _WHITESPACE.match(self.text, start).end())

    def _node(self):
        self.nodes += 1
        if self.nodes > self.node_budget:
            return "json_node_limit"
        return None

    def _container(self, depth):
        node_limit = self._node()
        if depth > self.limits["max_depth"]:
            return "nesting_limit"
        return node_limit

    def _value(self, start, depth, pointer, separators):
        end = start
        closers = []
        consumed = False
        limit = None
        while (token := self._token(end)) is not None:
            first = self.text[token.start()]
            end = token.end()
            issue = None
            if first in _CLOSERS:
                # The stack tracks delimiters only. This scan allocates no values
                # from a skipped subtree and is bounded by the admitted wire size.
                closers.append(_CLOSERS[first])
                issue = self._container(depth + len(closers))
            elif first in "]}":
                if not closers or closers.pop() != first:
                    break
            elif first in ",:":
                if not closers:
                    break
            elif first == '"':
                following = _WHITESPACE.match(self.text, end).end()
                if self.text[following:following + 1] != ":":
                    issue = self._node()
            else:
                issue = self._node()
                if not issue and first in "-0123456789" and end - token.start() > self.limits["max_number_chars"]:
                    issue = "number_limit"
            if self.nodes > self.node_budget and limit != "json_node_limit":
                if limit:
                    self.limited(limit, pointer)
                self.limited("json_node_limit", pointer)
                # Finish checking the wire boundary without decoding another
                # value. A closed enclosing item may hold usable text.
                limit = "json_node_limit"
            limit = limit or issue
            consumed = True
            if not closers:
                following = _WHITESPACE.match(self.text, end).end()
                if following < len(self.text) and self.text[following] in separators:
                    if limit:
                        self.limited(limit, pointer)
                        return OMITTED, following
                    try:
                        return self.decoder.decode(self.text[start:end]), following
                    except (ValueError, RecursionError):
                        break
                # In a prefix, a final number may still gain digits.
                if following != len(self.text) or first in "-0123456789" or limit:
                    break
                try:
                    return self.decoder.decode(self.text[start:end]), following
                except (ValueError, RecursionError):
                    break
        if limit and consumed:
            self.limited(limit, pointer)
            return OMITTED, None
        return None, None

    def _array(self, start, depth, pointer, element):
        values = []
        limited = False
        first = self._token(start)
        if first is not None and self.text[first.start()] == "]":
            return values, _WHITESPACE.match(self.text, first.end()).end(), limited
        while (token := self._token(start)) is not None:
            part = f"{pointer}/{len(values)}"
            record_entry = self.nodes <= self.node_budget
            if element and self.text[token.start()] == "{" and self._can_split(depth):
                value, end, fragment_limited = self._object(token.end(), depth + 1, part, element)
                limited |= fragment_limited
            else:
                value, end = self._value(token.start(), depth, part, ",]")
                limited |= value is OMITTED
            if end is None:
                if value is OMITTED and record_entry:
                    values.append(OMITTED)
                break
            separator = self.text[end:end + 1]
            if separator not in {"]", ","} and end != len(self.text):
                break
            if record_entry:
                values.append(value)
            if separator == "]":
                return values, _WHITESPACE.match(self.text, end + 1).end(), limited
            if end == len(self.text):
                break
            start = end + 1
        return values, None, limited

    def _object(self, start, depth, pointer, scope):
        members = []
        omitted_fields = set()
        limited = False
        end = None
        arrays = {}
        if scope in {"root", "response"}:
            arrays = _SELECTED_ARRAYS
        elif scope == "item":
            arrays = {"content": "part"}
        first = self._token(start)
        if first is not None and self.text[first.start()] == "}":
            return {}, _WHITESPACE.match(self.text, first.end()).end(), limited
        while (key_token := self._token(start)) is not None and self.text[key_token.start()] == '"':
            key = None
            exhausted = self.nodes >= self.node_budget
            if not exhausted or key_token.end() - key_token.start() <= _MAX_FIELD_TOKEN:
                try:
                    key = self.decoder.decode(key_token.group())
                except ValueError:
                    break
                if exhausted and key not in _SCOPE_FIELDS[scope]:
                    key = None
            colon = self._token(key_token.end())
            if colon is None or self.text[colon.start()] != ":":
                break
            start = _WHITESPACE.match(self.text, colon.end()).end()
            field = pointer if key is None else pointer + "/" + key.replace("~", "~0").replace("/", "~1")
            opener = self.text[start:start + 1]
            if scope == "event" and key in _EVENT_OBJECTS and opener == "{" and self._can_split(depth):
                value, end, fragment_limited = self._object(start + 1, depth + 1, field, _EVENT_OBJECTS[key])
                limited |= fragment_limited
                if value is OMITTED:
                    omitted_fields.add(key)
                elif end is not None:
                    omitted_fields.discard(key)
                    members.append((key, value))
            elif key in arrays and opener == "[" and self._can_split(depth):
                value, end, fragment_limited = self._array(start + 1, depth + 1, field, arrays[key])
                limited |= fragment_limited
                members.append((key, value))
            else:
                value, end = self._value(start, depth, field, ",}")
                if value is OMITTED:
                    if key in _SCOPE_FIELDS[scope]:
                        omitted_fields.add(key)
                    limited = True
                elif end is not None:
                    omitted_fields.discard(key)
                    members.append((key, value))
            if end is None:
                break
            if self.text[end:end + 1] == "}":
                end = _WHITESPACE.match(self.text, end + 1).end()
                break
            if self.text[end:end + 1] != ",":
                end = None
                break
            start = end + 1
            end = None
        value = self.decoder.object_pairs_hook(
            [(key, member) for key, member in members if key not in omitted_fields or key == "client_metadata"]
        )
        if scope == "event" and omitted_fields:
            # Losing a supplied selector, value, or control field is different
            # from a sender omitting it. Do not dispatch that event.
            return OMITTED, end, limited
        if scope in {"item", "part"} and limited and (end is None or not self._can_keep(scope, value, omitted_fields)):
            return OMITTED, end, limited
        return value, end, limited

    @staticmethod
    def _can_keep(scope, value, omitted_fields):
        kind = value.get("type")
        if scope == "item":
            message = kind == "message" or (kind is None and "content" in value)
            return message and not omitted_fields & _MESSAGE_FIELDS
        if scope == "part" and isinstance(kind, str) and kind in TEXT_PART_TYPES:
            field = "refusal" if kind == "refusal" else "text"
            return isinstance(value.get(field), str) and not omitted_fields & {"type", field}
        return False

    def _can_split(self, depth):
        if depth < self.limits["max_depth"] and self.nodes < self.node_budget:
            self._node()
            return True
        return False

    def payload(self, *, stream=False):
        start = _WHITESPACE.match(self.text).end()
        if self.text[start:start + 1] != "{":
            return {}
        self._node()
        value, end, _ = self._object(start + 1, 1, "", "event" if stream else "root")
        return {} if stream and (end != len(self.text) or value is OMITTED) else value
