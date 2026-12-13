"""Metered tool boundary; corpus data and query text never enter the log."""

from .query_log import QueryLogError
from .tools import ToolRegistry


class MeteredRegistry:
    def __init__(self, store, budget, query_log):
        self.registry = ToolRegistry(store)
        self.budget = budget
        self.query_log = query_log

    def list_tools(self):
        definitions = self.registry.list_tools()
        for tool in definitions:
            tool["description"] += " 返回受 token 预算限制；incomplete 不能解释为不存在。"
            meta = tool["outputSchema"]["properties"]["meta"]
            meta["properties"]["tokens"] = {"type": "integer", "minimum": 0,
                                              "maximum": self.budget.max_tokens}
        return definitions

    def call(self, name, arguments=None):
        reply = self.registry.call(name, arguments)
        meta = reply["structuredContent"]["meta"]
        # Keep the previously documented execution-time metric comparable.
        # Tokenization, log I/O, queueing and transport are measured separately
        # by end-to-end performance tests, not disguised as this metric.
        meta.update(ms_scope="tool_execution", query_log="recorded")
        final = self.budget.fit(reply)
        measured = final["structuredContent"]["meta"]
        try:
            self.query_log.append(name, measured["tokens"], measured["ms"],
                                  self.budget.encoding, measured["status"])
        except QueryLogError:
            # Never deliver an apparently successful unlogged result. There
            # cannot be a success record for a failed logging operation.
            payload = {"hits": [], "meta": {
                "tool": name, "status": "error", "ms": meta["ms"],
                "ms_scope": "tool_execution", "query_log": "failed",
                "index_generation": meta["index_generation"],
                "truncated": False, "has_more": None, "stop_reasons": [],
            }, "error": {"code": "query_log_unavailable",
                         "message": "查询日志暂时不可写；请由服务维护者检查日志路径后重试"}}
            return self.budget.fit({"content": [], "structuredContent": payload, "isError": True})
        return final
