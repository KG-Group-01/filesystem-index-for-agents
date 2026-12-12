# W4 开发进度：locate

当前完成文件名和路径检索，可通过命令行或 Python API 使用。原有 W2 `GraphStore.locate(relative_path)` 的精确定位语义保持不变。

```bash
python -m atlas locate --db /path/to/atlas.sqlite "Colormaps.ipynb"
python -m atlas locate --db /path/to/atlas.sqlite --limit 5 "bokeh serialization core"
```

Python 接口为 `GraphStore(db_path).search_files(query, limit=10, max_checks=200)`。返回 `hits` 和 `meta`；每条命中有 `path/file_id/score/why/confidence`，另附 `match_kind` 和最多三个其他匹配路径 `aliases`。

## 匹配与排序

依次优先：完整相对路径、完整文件名、去掉最后一个扩展名后的文件名、文件名子串、路径子串、全部关键词。多词用空白分隔，所有词都必须出现。同级优先保留用户原样指定的路径或文件名，再以原路径及文件 ID 稳定排序，不用修改时间或目录版本号推断“最新”。查询进行 Unicode NFKC、大小写和斜线归一化；返回路径始终保留实际磁盘拼写。

同名但不同内容的文件分别返回。同一内容的多个匹配路径合并，主路径取最高匹配等级；`aliases` 只包含本次已检查的其他匹配路径，不代表全部副本。`score` 是排序分值；`confidence` 是匹配规则强度，不是实测正确率，也不是 W3 关系的置信度。

## 新鲜度与范围

每次查询在同一只读 SQLite 事务中读取已扫描的有效元数据，排序后仅检查候选的当前文件状态。已删除、替换或修改的文件被跳过；其他进程完成重扫后，新索引在下次调用中可见。本阶段没有缓存、图扩展、正文检索、语义理解或拼写纠错。

- `limit` 为 1–50 个不同文件内容，默认 10。
- `max_checks` 为 1–5000 次磁盘状态检查，默认 200；另有最多 512 字符、32 个查询词的输入限制。
- `meta.has_more=true` 表示已确认还有一个有效的不同内容；`null` 表示检查预算用完，剩余不同内容的候选是否有效尚不清楚；`false` 表示没有更多不同内容，仍可能有未检查的别名。
- `meta.truncated` 标记检查预算或结果数量截断。`aliases_truncated` 单独标记别名未完整列出。空结果同时带有截断标记时，不能据此断言不存在目标。
- `meta.ms` 包含检索函数内部耗时。CLI 进程启动时间不在其中。

MCP 服务、统一上下文预算、实际 token 计量和 `query_log` 将在后续阶段接入。当前 `meta.tokens=null`、`token_count_method=not_measured`，不将估算值当作已测 token，也不声称已经满足 2k token 的完整验收。

## 验证

`python -B -m unittest discover -s tests -p 'test_*.py' -v` 包含排序、中文路径、同内容多路径、失效结果补位、外部重扫、预算截断及旧 W2 接口兼容测试。真实语料查询检查与 W5 的 Agent 任务完成率评测是不同范围的验证。

## 上游整合

本阶段基于 main 的 W2/W3 修复继续开发：保留原子建库、扫描代次保护、版本歧义/环处理及 `query/export --current-only`。Windows 使用原生句柄访问，POSIX 使用目录描述符；完整文件身份通过 SQLite INTEGER/BLOB 无损保存，schema 版本仍为 1。

真实语料、索引、导出图和含实际路径的本地验证报告不提交到 Git。此分支仍是阶段成果，尚未提供 `atlas serve` 或完整 MCP 工具。
