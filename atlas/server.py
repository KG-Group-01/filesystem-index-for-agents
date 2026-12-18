"""Read-only MCP stdio service backed by an operator-selected Atlas index."""

import asyncio
import sqlite3
import sys

import anyio
from mcp import MCPError
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import INVALID_PARAMS, CallToolResult, ListToolsResult, Tool

from .budget import TokenBudget
from .metering import MeteredRegistry
from .query_log import QueryLog, QueryLogError
from .store import GraphStore
from .tools import UnknownToolError


def create_server(store, *, token_encoding="o200k_base", token_limit=2000, query_log_path=None):
    """Expose bounded tool results and persist content-free query metrics."""
    budget = TokenBudget(encoding=token_encoding, max_tokens=token_limit)
    log_path = query_log_path if query_log_path is not None else store.path.with_name(store.path.stem + ".query-log.sqlite")
    query_log = QueryLog(log_path, index_path=store.path, corpus_root=store.scope.root)
    registry = MeteredRegistry(store, budget, query_log)
    definitions = [Tool.model_validate(item) for item in registry.list_tools()]
    # File checks are blocking. One worker keeps the event loop responsive to
    # protocol traffic while bounding active index work per server process.
    limiter = anyio.CapacityLimiter(1)

    async def list_tools(ctx, params):
        if params is not None and params.cursor is not None:
            raise MCPError(code=INVALID_PARAMS, message="工具列表没有后续页；请省略 cursor")
        return ListToolsResult(tools=definitions)

    async def call_tool(ctx, params):
        try:
            result = await anyio.to_thread.run_sync(
                registry.call, params.name, params.arguments, limiter=limiter,
            )
        except UnknownToolError as error:
            raise MCPError(code=INVALID_PARAMS, message=str(error)) from None
        return CallToolResult.model_validate(result)

    return Server(
        "filesystem-atlas", version="0.1.0",
        instructions="只读查询已授权索引。结果不完整时不能断言不存在。token 统计包含文本和结构化结果两份，具体分词口径见 meta；不代表模型总计费。",
        on_list_tools=list_tools, on_call_tool=call_tool,
    )


async def _run(store, **options):
    server = create_server(store, **options)
    # The SDK owns UTF-8 framing, discovery/initialization, cancellation and
    # stdout isolation. Never print a banner or a CLI JSON result on this path.
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def serve(db_path, *, token_encoding="o200k_base", token_limit=2000, query_log_path=None):
    """Serve until stdin closes; startup failures never write to protocol stdout."""
    try:
        store = GraphStore(db_path)
        with store.scope.open_root():
            pass
    except (OSError, ValueError, sqlite3.Error):
        print("atlas serve: index or authorized directory is unavailable; verify --db and the scan root.",
              file=sys.stderr)
        return 1
    try:
        asyncio.run(_run(store, token_encoding=token_encoding, token_limit=token_limit, query_log_path=query_log_path))
    except KeyboardInterrupt:
        return 130
    except ImportError:
        print('atlas serve: install complete MCP support with python -m pip install ".[mcp]"', file=sys.stderr)
        return 2
    except (QueryLogError, ValueError, OSError):
        print("atlas serve: token configuration or query log is unavailable; verify encoding/cache, budget and log path.", file=sys.stderr)
        return 1
    return 0
