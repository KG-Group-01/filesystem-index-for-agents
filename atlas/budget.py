"""Measure both MCP payload copies and limit the context returned to a host."""

from copy import deepcopy
import json


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _add_reason(meta, key):
    reasons = meta.setdefault(key, [])
    if "token_budget" not in reasons:
        reasons.append("token_budget")


def _mark_cut(meta, *, more, error=False):
    meta["truncated"] = True
    _add_reason(meta, "stop_reasons")
    if error:
        meta["status"] = "error"
        meta["has_more"] = None
    else:
        meta["status"] = "incomplete"
        if more:
            meta["has_more"] = True
    if meta["tool"] == "read" and not error:
        _add_reason(meta, "truncation_reasons")


def _set_read_text(meta, hit, text):
    hit["text"] = text
    meta["characters_returned"] = len(text)
    meta["bytes_returned"] = len(text.encode("utf-8"))
    # bytes_read measures completed filesystem I/O and may include a BOM.


class TokenBudget:
    """Fit a registry result into a combined content/structuredContent budget."""

    def __init__(self, encoding="o200k_base", max_tokens=2000):
        if not isinstance(encoding, str) or encoding not in ("o200k_base", "cl100k_base"):
            raise ValueError("encoding must be o200k_base or cl100k_base")
        if type(max_tokens) is not int or not 512 <= max_tokens <= 2000:
            raise ValueError("max_tokens must be an integer from 512 to 2000")
        import tiktoken

        self.encoding = encoding
        self.max_tokens = max_tokens
        self._encoder = tiktoken.get_encoding(encoding)

    def _measure(self, data):
        """Return the exact canonical text if both copies fit, including tokens itself."""
        meta = data["meta"]
        meta["tokens"] = 0
        # Both supported BPEs isolate ASCII digit runs. In a budget <=2000 the
        # final count contains 1..4 digits, which use at least one token and at
        # most one per digit. Replacing the one-token placeholder thus gives
        # only four candidate totals. Verify the entire emitted JSON for each.
        base = 2 * (len(self._encoder.encode_ordinary(_canonical(data))) - 1)
        for parts in range(1, 5):
            count = base + 2 * parts
            if count > self.max_tokens:
                break
            meta["tokens"] = count
            text = _canonical(data)
            if 2 * len(self._encoder.encode_ordinary(text)) == count:
                return text
        return None

    def _prefix(self, data, size, select):
        """Find a fitting prefix and verify its exact final representation."""
        low, high, best = 0, size, None
        while low <= high:
            length = (low + high) // 2
            select(length)
            if self._measure(data) is None:
                high = length - 1
            else:
                best = length
                low = length + 1
        if best is None:
            return None
        select(best)
        return self._measure(data)

    def _trim_hits(self, data):
        hits, meta = data["hits"], data["meta"]
        _mark_cut(meta, more=True)
        if meta["tool"] == "read":
            hit = hits[0]
            original = hit["text"]
            text = self._prefix(data, len(original), lambda n: _set_read_text(meta, hit, original[:n]))
            if text is not None:
                return text
            data["hits"] = []
            meta.update(characters_returned=0, bytes_returned=0)
            return self._measure(data)

        # File IDs, paths, routes and their evidence travel together. Never
        # skip an oversized high-ranked hit in order to substitute a later one.
        return self._prefix(data, len(hits) - 1, lambda n: data.update(hits=hits[:n]))

    def _compact(self, data, is_error, had_hits):
        # A maximum-sized seed list or diagnostic can exhaust a 512-token
        # budget even after all hits have been omitted. Preserve result state
        # and the source-read counters, and disclose the metadata projection.
        keep = ("tool", "status", "ms", "ms_scope", "query_log", "index_generation", "tokens", "token_limit",
                "token_encoding", "token_count_method", "tokens_scope", "truncated", "has_more",
                "stop_reasons", "exploration_incomplete", "result_limit_reached",
                "bytes_read", "characters_returned", "bytes_returned", "truncation_reasons")
        old = data["meta"]
        meta = {key: old[key] for key in keep if key in old}
        data["meta"] = meta
        data["hits"] = []
        meta["metadata_compacted"] = True
        if meta["tool"] == "read":
            meta.update(characters_returned=0, bytes_returned=0)
        _mark_cut(meta, more=had_hits, error=is_error)
        encoded = self._measure(data)
        if encoded is not None:
            return encoded
        if is_error:
            # Registry error codes are bounded enum-like identifiers; preserve
            # the code and a Unicode prefix of the original explanatory text.
            error = data["error"]
            message = error["message"]
            meta["error_message_truncated"] = True
            return self._prefix(data, len(message), lambda n: error.update(message=message[:n]))
        return None

    def fit(self, payload):
        """Create a fresh CallToolResult; the raw registry result is not mutated."""
        data = deepcopy(payload["structuredContent"])
        meta = data["meta"]
        meta.update(token_count_method="tiktoken.encode_ordinary", token_encoding=self.encoding,
                    tokens_scope="content_text+canonical_structured_content", token_limit=self.max_tokens)
        is_error = payload["isError"]
        hits = data["hits"]
        if meta["tool"] == "read" and not is_error and hits:
            _set_read_text(meta, hits[0], hits[0]["text"])
        encoded = self._measure(data)
        if encoded is None and hits and not is_error:
            encoded = self._trim_hits(data)
        if encoded is None:
            encoded = self._compact(data, is_error, bool(hits))
        if encoded is None:
            raise ValueError("registry metadata exceeds the token budget's minimum response envelope")
        return {**payload, "structuredContent": data, "content": [{"type": "text", "text": encoded}]}
