"""Transport-neutral MCP tool definitions and calls over one authorized index.

No server, JSON-RPC transport, token estimate or query log is implied here.
The transport must map UnknownToolError to a protocol-level invalid-params error.
"""

from copy import deepcopy
import json
import re
import sqlite3
from time import perf_counter

from .graph_tools import run_graph_tool
from .scope import ScopeError


class UnknownToolError(ValueError):
    """Unknown tool name; the MCP transport must produce a protocol error."""


def _integer(default, maximum, minimum=1):
    return {"type": "integer", "minimum": minimum, "maximum": maximum, "default": default}


_FILE = {"type": "string", "pattern": r"^f:[0-9a-f]{16}$", "maxLength": 18}
_PROJECT = {"type": "string", "pattern": r"^p:[0-9a-f]{8}$", "maxLength": 10}
_NODE = {"type": "string", "pattern": r"^(f:[0-9a-f]{16}|w:[0-9a-f]{12}|p:[0-9a-f]{8}|c:[0-9]{4})$", "maxLength": 18}
_RELATIONS = {"type": "array", "items": {"type": "string", "enum": [
    "NEXT_VERSION", "IN_WORK", "IN_PROJECT", "IN_CLASS"]}, "maxItems": 4,
    "uniqueItems": True}
_BUDGET = {"max_edges": _integer(1000, 5000), "max_checks": _integer(200, 5000)}
_LIMIT = _integer(10, 50)
_HOPS = _integer(2, 2, 0)

_OUTPUT = {
    "type": "object", "required": ["hits", "meta"],
    "properties": {
        "hits": {"type": "array", "items": {
            "type": "object", "required": ["path", "file_id", "score", "why", "confidence"],
            "properties": {
                "path": {"type": ["string", "null"]},
                "file_id": {"type": ["string", "null"]},
                "score": {"type": "number"},
                "why": {"type": "array", "items": {"type": "string"}},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
        }},
        "meta": {"type": "object", "required": [
            "tool", "status", "tokens", "ms", "index_generation", "truncated", "has_more"],
            "properties": {
                "tool": {"type": "string"},
                "status": {"type": "string", "enum": ["ok", "empty", "incomplete", "error"]},
                "tokens": {"type": ["integer", "null"], "minimum": 0},
                "ms": {"type": "number", "minimum": 0},
                "index_generation": {"type": ["integer", "null"]},
                "truncated": {"type": "boolean"},
                "has_more": {"type": ["boolean", "null"]},
            }},
        "error": {"type": "object", "required": ["code", "message"], "properties": {
            "code": {"type": "string"}, "message": {"type": "string"}},
            "additionalProperties": False},
    },
}


def _spec(name, description, properties, required=(), **constraints):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": properties,
                            "required": list(required), "additionalProperties": False, **constraints},
            "outputSchema": _OUTPUT,
            "annotations": {"readOnlyHint": True, "destructiveHint": False,
                            "idempotentHint": True, "openWorldHint": False}}


_TOOLS = [
    _spec("map", "概览有当前有效成员和证据支撑的项目、版本族与文件类；受预算限制，返回列表不代表全库统计。",
          {"kind": {"type": "string", "enum": ["all", "project", "work", "file_class"], "default": "all"},
           "limit": _LIMIT, **_BUDGET}),
    _spec("locate", "按文件名或相对路径检索，不搜索正文；同内容文件去重，返回有效相对路径和文件 ID。",
          {"query": {"type": "string", "minLength": 1, "maxLength": 512},
           "limit": _LIMIT, "max_checks": _BUDGET["max_checks"]}, ["query"]),
    _spec("versions", "查一个文件在最多两跳内已确认的版本关系或同版本族文件。保留边方向，不断言全局最新；空结果不代表没有未确认候选。",
          {"file_id": _FILE, "limit": _LIMIT, "hops": _HOPS, **_BUDGET}, ["file_id"]),
    _spec("expand", "从文件 ID 沿已验证的版本、版本族、项目或文件类最多扩展两跳；返回种子及关联文件、实际证据链和探索完整性。",
          {"seeds": {"type": "array", "items": _FILE, "minItems": 1, "maxItems": 10, "uniqueItems": True},
           "limit": _LIMIT, "hops": _HOPS, "rel_types": _RELATIONS, **_BUDGET}, ["seeds"]),
    _spec("project", "按项目 ID 查文件成员，或按文件 ID 查归属项目，支持经版本族两跳；两参数互斥，均不填时列项目。归属针对内容 ID，返回路径可能是项目外的同内容副本。",
          {"project_id": _PROJECT, "file_id": _FILE, "limit": _LIMIT, **_BUDGET},
          **{"not": {"required": ["project_id", "file_id"]}}),
    _spec("why", "解释两个不同文件/项目/版本族/文件类节点之间最多两跳的已验证关系，返回一条证据链。空结果仅表示限定关系和预算内没有证据。",
          {"source_id": _NODE, "target_id": _NODE, "hops": _HOPS,
           "rel_types": _RELATIONS, **_BUDGET}, ["source_id", "target_id"]),
    _spec("read", "读取索引中授权相对路径的 UTF-8 文本前缀；推荐传入 locate 返回的 expected_file_id，防止路径已指向其他内容。字节/字符上限不是 token 计量。",
          {"path": {"type": "string", "minLength": 1, "maxLength": 32768},
           "expected_file_id": _FILE, "max_bytes": _integer(4096, 65536),
           "max_chars": _integer(2000, 16000)}, ["path"]),
]
_BY_NAME = {spec["name"]: spec for spec in _TOOLS}


def _validate(value, schema, label="arguments"):
    """Validate the deliberately small subset used by this fixed tool catalog.

    This is not a general-purpose JSON Schema implementation. Catalog changes
    must extend this validator and the independent schema conformance tests.
    """
    kind = schema["type"]
    matches = {"object": type(value) is dict, "array": type(value) is list,
               "integer": type(value) is int, "string": type(value) is str}
    if not matches[kind]:
        raise ValueError(f"{label} 类型应为 {kind}")
    if kind == "object":
        properties = schema["properties"]
        if any(key not in properties for key in value):
            raise ValueError("arguments 含工具未声明的参数")
        missing = [key for key in schema["required"] if key not in value]
        if missing:
            raise ValueError("缺少必填参数：" + ", ".join(missing))
        forbidden = schema.get("not", {}).get("required", [])
        if forbidden and all(key in value for key in forbidden):
            raise ValueError("project_id 与 file_id 不能同时提供")
        for key, child in value.items():
            _validate(child, properties[key], key)
    elif kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema["maxItems"]:
            raise ValueError(f"{label} 数量超出允许范围")
        for item in value:
            _validate(item, schema["items"], label)
        if schema.get("uniqueItems") and len(set(value)) != len(value):
            raise ValueError(f"{label} 不允许重复项")
    elif kind == "integer":
        if not schema["minimum"] <= value <= schema["maximum"]:
            raise ValueError(f"{label} 超出允许范围 {schema['minimum']}..{schema['maximum']}")
    elif kind == "string":
        if (not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 32768)
                or "\0" in value or any(0xD800 <= ord(char) <= 0xDFFF for char in value)):
            raise ValueError(f"{label} 长度或字符无效")
        if "pattern" in schema and re.fullmatch(schema["pattern"], value) is None:
            raise ValueError(f"{label} ID 格式无效")
        if "enum" in schema and value not in schema["enum"]:
            raise ValueError(f"{label} 不在工具声明的可选值中")


def _error(code, message):
    return {"hits": [], "meta": {"has_more": None, "truncated": False},
            "error": {"code": code, "message": message}}


class ToolRegistry:
    """Seven read-only tools; the server selects the index, never the caller."""

    def __init__(self, store):
        self.store = store

    def list_tools(self):
        """Return independent MCP Tool definitions, without transport framing."""
        return deepcopy(_TOOLS)

    def call(self, name, arguments=None):
        """Return a CallToolResult; unknown names remain protocol-level errors."""
        if not isinstance(name, str) or name not in _BY_NAME:
            raise UnknownToolError("未知工具；请先读取工具列表")
        started = perf_counter()
        args = {} if arguments is None else arguments
        try:
            _validate(args, _BY_NAME[name]["inputSchema"])
            if name == "why" and args["source_id"] == args["target_id"]:
                raise ValueError("source_id 与 target_id 必须不同")
        except ValueError as error:
            result = _error("invalid_arguments", str(error))
        else:
            try:
                if name == "locate":
                    result = self.store.search_files(**args)
                elif name == "expand":
                    result = self.store.expand_files(**args)
                elif name == "read":
                    result = self.store.read_text(args["path"], **{key: value for key, value in args.items() if key != "path"})
                else:
                    result = run_graph_tool(self.store, name, args)
            except ScopeError:
                result = _error("scope_unavailable", "路径未获授权、未索引或已变化；请重新 locate，必要时由索引维护者重新扫描")
            except ValueError:
                result = _error("invalid_arguments", "参数不符合工具要求；请检查查询词、ID、路径与工具声明的限制")
            except sqlite3.Error:
                result = _error("index_unavailable", "索引暂时不可用；请由索引维护者检查数据库后重试")
            except OSError:
                result = _error("resource_unavailable", "授权文件资源暂时不可用；请检查索引和目录状态后重试")
        for hit in result["hits"]:
            if isinstance(hit["why"], str):
                hit["why"] = [hit["why"]]
            if name in ("map", "versions", "expand", "project", "why") and hit["file_id"]:
                hit["path_role"] = "verified_content_location"
        meta = result["meta"]
        meta.update(tool=name, tokens=None, token_count_method="not_measured")
        if name in ("map", "versions", "expand", "project", "why"):
            meta["file_identity"] = "content_id"
        meta.setdefault("index_generation", None)
        meta.setdefault("truncated", False)
        meta.setdefault("has_more", bool(meta["truncated"]) if name == "read" else None)
        if "stop_reasons" not in meta:
            reason = meta.get("stop_reason")
            meta["stop_reasons"] = ([reason] if reason and reason != "exhausted"
                                    else list(meta.get("truncation_reasons", [])))
        meta.setdefault("exploration_incomplete", meta.get("stop_reason") == "check_budget")
        is_error = "error" in result
        if is_error:
            meta["has_more"] = None
        meta["status"] = ("error" if is_error else "incomplete" if meta["truncated"]
                          or meta["exploration_incomplete"] else "ok" if result["hits"] else "empty")
        meta["ms"] = round((perf_counter() - started) * 1000, 3)
        # ASCII JSON keeps Windows pipes safe and faithfully preserves Unicode.
        return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=True, allow_nan=False)}],
                "structuredContent": result, "isError": is_error}
