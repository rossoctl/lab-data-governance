"""Recover complete Responses JSON fields and array entries after a structural limit."""

from __future__ import annotations

import re

_WHITESPACE = re.compile(r"[ \t\r\n]*")
_TOKEN = re.compile(r'"(?:[^"\\]++|\\[\s\S])*+"|[^ \t\r\n"{}\[\],:]+|[{}\[\],:]')
_CLOSERS = {"[": "]", "{": "}"}
_SELECTED_ARRAYS = {"input", "output", "instructions", "tools"}
OMITTED = object()


class JsonRecovery:
    """Scan bounded wire text, decoding only values inside the shared budget."""

    def __init__(self, text, limits, decoder, limited):
        self.text = text
        self.limits = limits
        self.decoder = decoder
        self.limited = limited
        self.nodes = 0

    def _token(self, start):
        return _TOKEN.match(self.text, _WHITESPACE.match(self.text, start).end())

    def _node(self):
        self.nodes += 1
        if self.nodes > self.limits["max_json_nodes"]:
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
            if self.nodes > self.limits["max_json_nodes"]:
                if limit and limit != "json_node_limit":
                    self.limited(limit, pointer)
                self.limited("json_node_limit", pointer)
                return OMITTED, None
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

    def _array(self, start, depth, pointer):
        values = []
        while (token := self._token(start)) is not None:
            if self.text[token.start()] == "]":
                end = _WHITESPACE.match(self.text, token.end()).end()
                return values, end
            value, end = self._value(token.start(), depth, f"{pointer}/{len(values)}", ",]")
            if end is None:
                if value is OMITTED:
                    values.append(OMITTED)
                break
            values.append(value)
            if self.text[end:end + 1] == "]":
                return values, _WHITESPACE.match(self.text, end + 1).end()
            if self.text[end:end + 1] != ",":
                break
            start = end + 1
        return values, None

    def _object(self, start, depth, pointer):
        payload = {}
        while (key_token := self._token(start)) is not None and self.text[key_token.start()] == '"':
            try:
                key = self.decoder.decode(key_token.group())
            except ValueError:
                break
            colon = self._token(key_token.end())
            if colon is None or self.text[colon.start()] != ":":
                break
            start = _WHITESPACE.match(self.text, colon.end()).end()
            field = pointer + "/" + key.replace("~", "~0").replace("/", "~1")
            if key in _SELECTED_ARRAYS and self.text[start:start + 1] == "[" and self._can_split(depth):
                value, end = self._array(start + 1, depth + 1, field)
                payload[key] = value
            else:
                value, end = self._value(start, depth, field, ",}")
                if end is not None and value is not OMITTED:
                    payload[key] = value
                elif value is OMITTED:
                    payload.pop(key, None)
            if end is None or self.text[end:end + 1] != ",":
                break
            start = end + 1
        return payload

    def _can_split(self, depth):
        if depth < self.limits["max_depth"] and self.nodes < self.limits["max_json_nodes"]:
            self._node()
            return True
        return False

    def payload(self):
        start = _WHITESPACE.match(self.text).end()
        if self.text[start:start + 1] != "{":
            return {}
        self._node()
        return self._object(start + 1, 1, "")
