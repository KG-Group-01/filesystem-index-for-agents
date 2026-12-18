# W4 交接：W5 接评测，W6 接演示

W4 把 W2 的本地文件索引与 W3 的关系图接成一个 MCP 服务。W5 用它比较 Agent 的任务完成率与成本，W6 用它展示一次答案怎样追溯到文件和证据。接入分支为 `codex/w4-main`；T11 验收提交为 `379ec0a`，当时 PR #7 处于草稿状态。实验应记录实际检出的完整提交号，审查及合并状态以 PR 页面为准。[PR #7](https://github.com/KG-Group-01/filesystem-index-for-agents/pull/7)

## 接收人在自己的机器上启动

在仓库根目录、已激活的 Python 3.11+ 环境中执行。以下假设已获授权的语料位于仓库旁的 `atlas-corpus`，索引与日志放到语料外的 `atlas-run`。把这两个路径替换为本机位置。

```sh
python -m pip install -e ".[mcp]"
python -X utf8 -m atlas scan --root "../atlas-corpus" --db "../atlas-run/atlas.sqlite"
python -X utf8 -m atlas build --db "../atlas-run/atlas.sqlite"
python -X utf8 -m atlas serve --db "../atlas-run/atlas.sqlite"
```

`serve` 通过标准输入/输出等待 MCP 请求。实际接入时由客户端启动最后一条命令：`command` 填上述环境的 Python 绝对路径，`args` 填 `["-m", "atlas", "serve", "--db", "本机索引的绝对路径"]`。用 `tools/list` 看到下列七项，再对一个已知文件调用 `locate → read`。首次使用分词器须能下载词表，离线演示前可用 `python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"` 预热同一环境。

交付脚本位于源码仓库的 `scripts/`，需要保留该目录；安装 wheel 后可在任意目录运行 `atlas` 服务，但 wheel 不安装仓库脚本。Windows 命令使用 `-X utf8` 避免旧代码页管道影响中文/emoji。

若使用自定义分词缓存，先在准备阶段将 `TIKTOKEN_CACHE_DIR` 指向一个本机绝对路径并预热词表，再在宿主 MCP 条目的 `env` 中显式设置同一路径。SDK 子进程不保证继承该变量；换账号或离线环境要带上对应缓存。生成示例的 `mcp-client.json` 会保留显式缓存变量。下载词表不需要模型 API key。

**换到 MacBook 或其他机器时，在接收机上对获授权的语料重新执行 `scan` 和 `build`，使用新的本地索引。** 索引绑定绝对根目录、设备与文件身份；读取还会检查大小、mtime 和 ctime。复制 Windows 的 SQLite 或只保留原 mtime 都无法重建这些绑定。在原机更新语料后，先重扫、重建，再重新定位文件。

## 七个工具怎么接

| 工具 | 输入与结果 |
|---|---|
| `map` | 可传 `kind`，列出有当前有效成员支撑的项目、作品或文件类。 |
| `locate` | 传 `query`，按文件名和相对路径匹配。相同内容合并，返回可用的 `path` 和 `file_id`。 |
| `read` | 传命中的原样相对 `path`，建议附 `expected_file_id`。返回受限 UTF-8 前缀；PDF、Office 等返回格式错误。 |
| `versions` | 传 `file_id`，查最多两跳内的版本或同作品文件。`NEXT_VERSION` 表示已确认的先后；共享 `IN_WORK` 只说明同族。 |
| `expand` | 传 `seeds` 和可选 `rel_types`，返回种子及最多两跳可达的文件。 |
| `project` | 传 `file_id` 查归属，或传 `project_id` 查成员；两者都省略时列出项目。 |
| `why` | 传不同的 `source_id` 和 `target_id`，返回一条已核验的关系链。读 `via.steps` 中原边的 `src,rel,dst`、行走 `direction` 和证据。 |

从文件名或路径关键词开始，MCP 客户端先调用 `locate(query=...)`，再把命中的文件 ID 传给 `expand(seeds=[...])`。`locate` 做文件名/路径词法匹配，不搜索正文或执行语义理解。`expand` 将显式种子和经核验的关系结果放在同一列表中排序，种子计 100 分，其他文件按关系链强度排序。原查询文本只传给了 `locate`。需要在一次操作中用词法分和图关系分混合排序时，可在本机调用 Python 的 `GraphStore.search_graph(query, ...)` 或 CLI 的 `atlas search`。W5 使用七工具服务时，应分别记录 `locate` 和 `expand` 两次调用及其成本。

客户端优先读 `structuredContent.hits` 与 `structuredContent.meta`；`content[0].text` 是同一结果的 JSON。文件 ID 标识内容，一份内容可能有多个相对路径。项目或作品的命中以 `id,type,name` 标识，`path/file_id` 可为 `null`。服务只读部署者指定索引所授权的文件，客户端不能传入新的根目录。各工具的参数和限制可从 `tools/list` 取得。[完整接口说明](README_W4.md)

先看 `isError`，再解释命中。已知工具的非法参数、越界读取等会返回 `isError=true` 和 `error.code`；未知工具触发 JSON-RPC `-32602`。`status=empty` 表示限定查询已完成且无命中。`incomplete` 时保留已验证命中，读 `stop_reasons`：`has_more=true` 表示确有有效结果或正文被省略，`null` 表示剩余情况未确定。空列表若带 `incomplete`，不能直接作为无答案题的正确拒答。

## W5 的对照与计量

| 实验档 | W5 在评测程序中配置的可见工具 |
|---|---|
| 裸 Agent | 使用约定的基础文件访问能力，关闭 Atlas。 |
| 只加索引 | 在相同基础能力上，仅开放 Atlas 的 `locate`、`read`。 |
| 索引 + 图 | 在相同基础能力上，开放全部七个工具。 |

上表是可执行的三档配置建议。`atlas serve` 默认发布七项，W5 需在宿主中同时限制提供给模型的工具声明和实际调用。开跑前冻结同一模型版本、任务集与真值、语料快照、提示和 Agent 设置、种子、总 token 与调用预算。用 W1 的真值判定每题完成情况，按题型检查“明确文件名”一类是否达到裸 Agent 的完成率；三档对照和消融结论由 W5 的正式运行产生。

每个实验档/轮次用独立的 `--query-log` 路径，评测程序另记任务 ID、客户端往返耗时和模型用量。服务默认以 `o200k_base` 计每次工具回包至多 **2,000 tokens**：分别计算全部文本内容和 `structuredContent` 紧凑、键排序 JSON 的 token，再求和。这个数覆盖两份工具结果；模型提示、历史、模型输出、协议封装和多次调用的累计成本另外统计。

日志六列为 `ts,tool,tokens,ms,encoding,status`。`ts` 为 UTC 写入时间，`ms_scope=tool_execution` 只计参数校验与工具执行。端到端往返需在客户端围住 `await client.call_tool(...)` 计时，包含排队、分词、写日志和传输。可在本轮 SQLite 日志上运行：

```sql
SELECT tool, status, COUNT(*) AS calls, SUM(tokens) AS tool_tokens,
       ROUND(AVG(ms), 2) AS mean_tool_ms
FROM query_log GROUP BY tool, status ORDER BY tool, status;

SELECT COUNT(*) AS logged_calls,
       SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS tool_errors,
       SUM(CASE WHEN status = 'incomplete' THEN 1 ELSE 0 END) AS incomplete_calls
FROM query_log;
```

错误调用也消耗资源，应保留在成本统计中；工具成功次数不能当作 Agent 答对的题数。日志写入失败会返回 `query_log_unavailable`，该次没有日志行。未知工具等协议错误也没有日志行。请求若在执行后取消，服务可能已记账，客户端尚未收包。日志不带题目 ID、查询词、路径或正文。

## W6 的演示与可引用数字

用一个尚不存在的新目录运行公开合成演示：`python -X utf8 scripts/demo_w4.py --output .local/w4-demo`。`.local/` 已被仓库忽略；生成目录需位于现有授权语料根外。讲解时让观众看到 `locate` 返回的 ID、`why` 的边方向和证据、`read` 的正文前缀，把合成版本链标为演示数据。默认七次调用都有命中；如需演示无版本证据的反例，可另用生成的MCP配置先 `locate(query="演示/pyproject.toml")`，再对该文件ID调用 `versions`，应得到 `hits=[]、status=empty、has_more=false`。这两次后续调用会追加日志，不属于初次七行快照。当前真实索引有 6,244 个文件位置、4,463 个内容 ID，已确认的 `NEXT_VERSION` 边为 0；真实场景参数与语料保留在获授权机器上，公开演示不依赖这些文件。

T11 在原生 Windows 上测了四组真实两跳扩展。共 **824 次**（4 次首调、20 次预热、800 次正式调用），每次都返回非种子文件和完整两跳证明，观测最大客户端往返 **133.27 ms**。查询受边数、文件核验和回包预算限制，3,280 成员的大类按预算探索。独立稳定性实验故意锁住日志，约 5.5 秒后得到可恢复错误；500 ms 对应正常资源条件下的本机实测。系统演示可标注这些指标的 T11 来源；正式报告按组内约定引用 W5 的 `results.json`，包括 Agent 三档完成率及消融结果。[T11 方法与复测入口](README_W4.md#性能与稳定性验收t11)

## 交付物和第一次验证

| 文件/入口 | 用途 |
|---|---|
| `atlas serve` | 安装后的七工具服务；需要本机索引和可写的独立日志。 |
| `README_W4.md` | 输入/输出、错误与预算、实际验收口径。 |
| `scripts/demo_w4.py --output .local/w4-demo` | 在全新目录自动创建合成语料、W2索引和W3图，真实调用七工具；已有目录会拒绝。 |
| `scripts/benchmark_mcp.py` | 用自己的私有场景复测MCP往返延迟，完整保留样本和失败。 |
| `examples/w4/` | 由已验证合成运行导出的七工具声明、响应和七行日志样例。 |

示例成功会输出 `success=true,tools=7,query_log_rows=7,index_unchanged=true`。生成目录内包含 `corpus/`、`atlas.sqlite`、`query-log.sqlite`、`results.json`、`tools.json`、`query-log-sample.json`、`mcp-client.json` 与 `benchmark-cases.json`。版本关系由真正的 W3 `rebuild` 根据合成v1/v2文件推断，不代表真实语料已确认版本链。

`mcp-client.json` 使用本机解释器、索引和日志的绝对路径，可从其他工作目录启动；它含机器路径，应保留在本地。示例完成后再次使用该配置会继续向日志追加记录，七行JSON样例是初次演示的快照。复制到另一台机器时重新运行生成器。

可用生成的场景直接复测，不必手填ID：

```sh
python -X utf8 scripts/benchmark_mcp.py --db .local/w4-demo/atlas.sqlite --cases .local/w4-demo/benchmark-cases.json --output .local/w4-demo/bench.json --query-log .local/w4-demo/bench.sqlite --repeats 20 --warmups 5
```

`bench.json` 和 `bench.sqlite` 也须是新路径，重复实验换名保存。合成示例只验证接线和功能，不能代替真实语料的正式完成率/性能结果。

## 权限从哪里确认

- **GitHub 仓库**：仓库或组织给成员分配的角色决定代码仓库可读、可推送和可管理的范围，受保护分支另有合并要求。
- **GitHub 连接器**：连接器使用其授权身份、获准仓库范围及操作权限。单独确认它能否读目标仓库或执行所需操作。
- **本地 MCP 服务**：由部署者在本机选定索引，索引绑定授权目录和排除规则。GitHub 入组或连接器授权不会改变本地文件范围。


## T14/T15 目录版本补充

目录版本候选通过 [只读候选工具](README_DIRECTORY_VERSIONS.md) 提取；事先核实来源的样例可通过 [隔离图验收脚本](README_DIRECTORY_PILOT.md) 复验版本方向和 MCP 接口。该补充需要 [PR #8](https://github.com/KG-Group-01/filesystem-index-for-agents/pull/8) 的 `codex/w4-directory-candidates` 分支，并记录其精确提交；前文 PR #7 分支提供核心七工具服务。试点只修改新副本，原库的版本边数量保持不变。W5 接收时应明确使用哪个图快照，并冻结对应任务真值。
