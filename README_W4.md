# W4：图检索与 MCP stdio 服务

给 W5/W6 的运行、评测和演示入口见 [W4 交接说明](W4_HANDOFF.md)；公开合成响应和日志样例见 [examples/w4](examples/w4)。

当前完成文件名/路径检索、受限文本读取、两跳图扩展、混合排序及七个 MCP 工具的统一调用接口；工具可通过 Python 调用，也可经 `atlas serve` 连接 MCP 客户端。原有 W2 `GraphStore.locate(relative_path)` 的精确定位语义保持不变。

```bash
python -m atlas locate --db /path/to/atlas.sqlite "Colormaps.ipynb"
python -m atlas locate --db /path/to/atlas.sqlite --limit 5 "bokeh serialization core"
```

Python 接口为 `GraphStore(db_path).search_files(query, limit=10, max_checks=200)`。返回 `hits` 和 `meta`；每条命中有 `path/file_id/score/why/confidence`，另附 `match_kind` 和最多三个其他匹配路径 `aliases`。

## 匹配与排序

依次优先：完整相对路径、完整文件名、去掉最后一个扩展名后的文件名、文件名子串、路径子串、全部关键词。多词用空白分隔，所有词都必须出现。同级优先保留用户原样指定的路径或文件名，再以原路径及文件 ID 稳定排序，不用修改时间或目录版本号推断“最新”。查询进行 Unicode NFKC、大小写和斜线归一化；返回路径始终保留实际磁盘拼写。

同名但不同内容的文件分别返回。同一内容的多个匹配路径合并，主路径取最高匹配等级；`aliases` 只包含本次已检查的其他匹配路径，不代表全部副本。`score` 是排序分值；`confidence` 是匹配规则强度，不是实测正确率，也不是 W3 关系的置信度。

## 新鲜度与范围

每次查询在同一只读 SQLite 事务中读取已扫描的有效元数据，排序后仅检查候选的当前文件状态。已删除、替换或修改的文件被跳过；其他进程完成重扫后，新索引在下次调用中可见。locate 本身没有缓存、图扩展、正文检索、语义理解或拼写纠错；图扩展使用下文独立的 search/expand 接口。

- `limit` 为 1–50 个不同文件内容，默认 10。
- `max_checks` 为 1–5000 次磁盘状态检查，默认 200；另有最多 512 字符、32 个查询词的输入限制。
- `meta.has_more=true` 表示已确认还有一个有效的不同内容；`null` 表示检查预算用完，剩余不同内容的候选是否有效尚不清楚；`false` 表示没有更多不同内容，仍可能有未检查的别名。
- `meta.truncated` 标记检查预算或结果数量截断。`aliases_truncated` 单独标记别名未完整列出。空结果同时带有截断标记时，不能据此断言不存在目标。
- `meta.ms` 包含检索函数内部耗时。CLI 进程启动时间不在其中。

上述底层 API/CLI 保持 `meta.tokens=null,token_count_method=not_measured`。实际 MCP 服务已通过 T10 接入分词预算和 query_log；统计口径及本机验收见下文 T10/T11。

## read：受限文本预览

```bash
python -m atlas read --db /path/to/atlas.sqlite "课程/讲义.md"
python -m atlas read --db /path/to/atlas.sqlite --max-bytes 4096 --max-chars 1200 "课程/讲义.md"
```

Python 接口：`GraphStore(db_path).read_text(relative_path, *, max_bytes=4096, max_chars=2000, expected_file_id=None)`。

路径必须使用 `locate` 返回的原样相对路径和正斜线。可将命中的 `file_id` 传入 `expected_file_id`（CLI 为 `--file-id`）；如果路径已被重新扫描为另一份内容，读取会拒绝并提示重新定位。原 W2 `open_file()` 的二进制流接口保持不变。

### 支持范围与返回

本阶段读取常见纯文本格式和无扩展名文件，采用严格 UTF-8，兼容 UTF-8 BOM。支持 Markdown、Python/其他常见源码、JSON、CSV、HTML/XML、配置、日志等；完整扩展名列表见 [reader.py](atlas/reader.py) 的 `TEXT_SUFFIXES`。`.ipynb` 返回原始 JSON 文本前缀，不提取单元格、不执行代码。

成功返回统一的 `hits` / `meta`：唯一命中包含 `path/file_id/score/why/confidence`，另有 `text` 和 `encoding`。`score=1` 与 `confidence=1` 表示精确路径和索引身份校验规则通过，不是语义匹配概率。`meta` 包含：

| 字段 | 含义 |
|---|---|
| `status` | 成功为 `ok`，格式/编码不支持时为相应错误码 |
| `index_generation` | 本次读取采用的索引快照代次 |
| `file_size_bytes` / `bytes_read` | 已索引文件大小 / 本次读取的正文源字节数 |
| `characters_returned` | 实际返回的 Unicode 字符数；不是 token 数 |
| `max_bytes` / `max_chars` | 本次请求采用的上限 |
| `truncated` / `truncation_reasons` | 成功预览是否截断；原因是 `byte_limit`、`character_limit`，或两者 |
| `content_scope` | 固定为 `file_prefix`，从开头读取；预算内的小文件可完整返回，不验证未读取的部分 |
| `tokens` / `token_count_method` / `ms` | 底层 API/CLI 为 `null` / `not_measured`，以及函数内部耗时；MCP 返回实际 token |

`max_bytes` 必须是 1–65,536 的整数，`max_chars` 必须是 1–16,000 的整数，Python 布尔值不作为整数接受。源文件读取使用无缓冲的限量调用，不为判断截断多读一个字节，也不触发全文件哈希；系统缓存和磁盘块大小不计入应用层字节预算。内存中仅保留受限前缀。截断位置落在多字节字符中间时不返回半个字符；真实 EOF 处存在不完整字符则返回编码错误。字符上限按 Unicode 码点计，保留原换行；UTF-8 BOM 不进入正文。空文本文件是成功结果。

PDF、Office、图片、压缩包等不作文本提取。未支持的扩展名、已识别的二进制文件头或非文本控制字符返回 `unsupported_format`；识别到 UTF-16/UTF-32 BOM 或无效 UTF-8 时返回 `unsupported_encoding`。错误结果是 `hits=[]`，另有 `error.code/message`，不附带部分正文，CLI 输出 JSON 并以 1 退出。格式和编码识别只检查实际读取的前缀；错误结果的 `truncated=false` 不表示全文已读取或可解码。

### 授权与新鲜度

只读取授权根内、未排除且仍有效的索引位置，不跟随符号链接/重解析点。读取采用同一索引快照和安全文件句柄，要求设备、文件身份、大小、mtime、ctime 均与索引一致，并在读取后核对句柄、路径和根目录。读取过程发现变化时，不返回已读正文。

新 `read` 的校验比旧二进制接口更保守：即便只是 ctime 等元数据变化，也要求重新扫描；这样避免旧接口为确认内容未变而全量重新计算哈希。旧 `open_file` 保留原有兼容行为。路径越界、被排除、未索引、失效或预期文件 ID 不匹配，会抛出 `ScopeError`；非法参数抛出 `ValueError`。CLI 沿用 `atlas` 的 stderr 错误信息和非零退出状态。

CLI 的 JSON 使用 ASCII 转义，确保 Windows 的 GBK 等管道也能输出中文与 emoji；JSON 解析后会还原原文。文本读取已接入下文 ToolRegistry 的 read 工具；原 API 和 CLI 的错误语义保持。MCP 的统一 token 预算与查询日志已接入，`atlas serve` 见下文。

## 图扩展与混合排序

```bash
python -m atlas search --db /path/to/atlas.sqlite --rel IN_PROJECT "报告.md"
python -m atlas search --db /path/to/atlas.sqlite --seed-limit 1 --hops 2 "报告.md"
```

新增两个 Python 接口：

- `search_graph(query, *, limit=10, seed_limit=5, hops=2, rel_types=None, max_edges=1000, max_checks=200)`：用现有文件名/路径规则选择有效种子，再查找预算内可达文件。
- `expand_files(seeds, *, limit=10, hops=2, rel_types=None, max_edges=1000, max_checks=200)`：输入 `locate` 返回的文件 ID 序列，直接扩展；对应命令为 `atlas expand --db INDEX FILE_ID ...`。

`search` 的 CLI 选项为 `--limit / --seed-limit / --hops / --max-edges / --max-checks`；Python 的 `rel_types` 对应可重复的 `--rel`。`expand` 没有 `--seed-limit`，接收 1–10 个不同文件 ID。`limit` 为 1–50，`seed_limit` 为 1–10，`hops` 为 0–2，`max_edges` 和 `max_checks` 为 1–5,000，Python 布尔值不作为整数接受。默认沿 `NEXT_VERSION / IN_WORK / IN_PROJECT / IN_CLASS` 四种关系扩展，`rel_types=[]` 选择零条边，`hops=0` 只返回有效种子。

种子选择、图关系及索引代次来自同一个 SQLite 只读事务。原 `search_files()`、精确 `locate()`、`query()` 的行为保持。新检索只做严格文件元数据检查，不读取正文或为 ctime 变化重算文件哈希；遇到仅元数据变化而无法确认的文件，会标明结果不完整，要求重新扫描。

### 返回范围与解释

返回集是**所选种子和图上可达的文件**。`seed_limit` 决定扩展起点，不代表返回所有词法匹配；未选入种子且未沿图到达的词法候选不包含在这次结果中。每个内容 ID 最多返回一条结果和一条最佳已核验关系链。文件位置须真实有效：已消失的匹配路径不能借同内容的其他路径冒充命中，也不能为它们提供词法加分。

命中继续使用 `path/file_id/score/why/confidence`，增加 `match_kind`、`score_components` 和 `via`。`via` 给出 `seed_file_id`、`hops` 及 `steps`。每一步保留边原始 `src/rel/dst`，另以 `direction=forward/reverse` 表明实际行走方向；原边的置信度和已验证证据也保留。所有引用先完整校验，再展示最多 4 项证据、每项最多 8 个引用和 160 字符说明；同时返回总数量与相应截断标记，不把摘要当作完整原始证据。

例如 `文件 A → IN_PROJECT → 项目 ← IN_PROJECT ← 文件 B` 表示两文件共属该项目，不表示 A 引用 B。版本边反向行走也不改变它原本的早晚方向。本功能只使用已入库且证据有效的关系，不把候选写成事实、不把“最新文件”当作默认排序目标。

### 排序

图强度为：种子的词法规则置信度 × 每一步的（边置信度 × 关系权重 × 0.8 跳数衰减）。显式 ID 种子的初始强度为 1。关系权重依次为 `NEXT_VERSION=1`、`IN_WORK=0.9`、`IN_PROJECT=0.7`、`IN_CLASS=0.3`。

- 直接种子保留原词法分；显式 ID 种子为 100 分，不因绕环返回而加分。
- 图到达文件若有真实有效的词法匹配，得分为原词法分 + 5 × 图强度。
- 纯图结果得分为 49 × 图强度。

因此词法命中排在纯图结果前，原词法规则等级也保持。相同文件经多条路径到达时保留最佳链，不因副本多或重复种子额外加分。平分时使用固定次序，重复调用可复现排序。分数和置信度是规则强度，不是 W5 实测正确率。

### 完整性与预算

文件、目录和每条边的证据引用都要通过验证。项目、版本族、文件类必须有有效成员支撑；循环互相引用但没有独立有效成员的语义节点不能证明自己。支撑验证也消耗本次共享预算；它不增加返回路径的业务跳数。

`meta` 包含索引代次、实际种子 ID、文件系统检查次数 `checked_locations`、检查的不同边数 `examined_edges`、`truncated` 和 `stop_reasons`。`exploration_incomplete` 单独标记探索未完成，`result_limit_reached` 标记已验证结果超过返回上限，`seed_selection_limited` 标记词法候选多于所选起点。`ranking_scope=validated_candidates` 表示只在预算内发现且验证的候选中排序，不保证尚未探索区域没有更高分结果。

`has_more=true` 仅表示已经核实还有未返回的有效文件；探索未完成且不能确定是否还有时为 `null`；完整穷尽且没有额外有效结果时才为 `false`。结果数量截断与探索预算不足分别报告。一个带不完整标记的空结果不能解释为“不存在相关文件”。

词法阶段按路径顺序最多读取 50,000 条活跃位置元数据，超过时标记 `metadata_budget`；不会把这个前缀内的排名当作整个索引的完整排名。单边证据上限 16 KiB、一次请求累计证据上限 256 KiB；超过预算的证据整体跳过并标不完整，不通过删减引用伪造完整验证。图扩展没有采用全库导出或全库成员新鲜度闭包；按索引稳定取候选，避免大型文件类触发全组置信度排序。

这些是查询工作量边界，不是操作系统 I/O 的实时截止承诺。两跳 <500ms 不能仅由预算参数推出；本次本机实测结果与边界见下文 T11。底层检索 API 的 `tokens` 仍为 `null`；通过 `atlas serve` 调用时，会按下文 T10 进行实际分词、预算裁剪与日志记录。

## 七个工具的统一接口（T08）

`atlas.tools.ToolRegistry` 提供七个 MCP 工具的声明与调用适配。下文的 T09 服务已接入 JSON-RPC 与 stdio。索引和工具调用层仍只用 Python 标准库，服务另需可选 MCP SDK。

```python
from atlas.store import GraphStore
from atlas.tools import ToolRegistry

tools = ToolRegistry(GraphStore("/path/to/atlas.sqlite"))
definitions = tools.list_tools()                 # 七项 Tool 声明
reply = tools.call("locate", {"query": "报告.md"})
data = reply["structuredContent"]               # {hits, meta, error?}
if data["hits"]:
    hit = data["hits"][0]
    preview = tools.call("read", {"path": hit["path"], "expected_file_id": hit["file_id"]})
```

| 工具 | 参数 | 返回语义 |
|---|---|---|
| `map` | `kind=all`，可选 `project/work/file_class`；`limit=10` | 有当前有效文件支撑的项目、版本族和文件类，每项附一条成员证据链；不返回全库统计 |
| `locate` | 必填 `query`；`limit=10,max_checks=200` | 复用文件名/路径检索、内容去重和别名；不搜索正文 |
| `versions` | 必填 `file_id`；`limit=10,hops=2` | 沿 `NEXT_VERSION/IN_WORK` 返回版本相关文件，排除输入文件；原始边方向与实际行走方向分别保留 |
| `expand` | 必填 `seeds`（1–10 个不同文件 ID）；`limit=10,hops=2,rel_types` | 复用图扩展与排序，返回有效种子及预算内关联文件 |
| `project` | 可选 `project_id` 或 `file_id`，二者互斥；`limit=10` | 按项目查询文件成员，或按文件查询项目，均包含经版本族连接的两跳；都不填时列出项目 |
| `why` | 必填且不同的 `source_id,target_id`；`hops=2,rel_types` | 在限定关系内找到并返回一条已验证证据链；支持文件、项目、版本族和文件类 ID |
| `read` | 必填 `path`；`expected_file_id,max_bytes=4096,max_chars=2000` | 受限 UTF-8 文本前缀；沿用已授权路径与文件身份检查 |

除 `locate/read` 外五项均接受 `max_edges=1000,max_checks=200`，各为 1–5000；图证明和业务遍历共享预算。`limit` 为 1–50；`hops` 为 0–2，`versions/why` 的 0 跳返回空结果。`rel_types` 只接受四种已支持的关系，无此参数时全选，空数组表示不走边。所有工具拒绝未声明参数、错误类型、整数位置的布尔值、重复数组项和错误 ID。索引路径及授权根由服务持有者配置，调用参数不能更换它们。

声明采用 [MCP Tools 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) 的 `inputSchema/outputSchema` 和只读注解。每次调用返回 `content`（序列化 JSON 文本）、同内容的 `structuredContent`、`isError`。ToolRegistry 自身不处理协议握手，由下文服务处理。调用未知工具抛出 `UnknownToolError`，服务传输层将其映射为协议错误；工具参数和执行问题通过 `isError=true` 返回，让客户端可以修正后重试。

`structuredContent` 统一为 `hits/meta`，错误时另有 `error.code/message`。文件命中保留 `path/file_id/score/why/confidence`；`why` 在工具层统一为字符串数组。语义实体命中的 `path/file_id=null`，另有 `id/type/name/name_truncated`；名称最多 160 个码点，图证据的摘要限制沿用图扩展。不会输出节点任意 `props` 或数据库配置中的绝对根。

所有工具的 `meta` 包含 `tool,status,tokens,token_count_method,ms,index_generation,truncated,has_more,stop_reasons`。`status` 为 `ok/empty/incomplete/error`：已穷尽但无结果是 `empty`，受限输出或未完成探索是 `incomplete`，无证据不是执行错误。`has_more` 保留已确认更多（true）、不能确定（null）、限定查询完整且没有更多（false）的区别；文本读取则表示有效文本预览是否截断。错误的 `has_more=null`。耗时为参数校验与工具执行耗时，不包括传输、客户端渲染或模型调用。

版本工具只返回已经入库、当前证据有效的关系。它不会读取或提交外部候选报告，不输出未经证明的全局最新版本；同版本族也不能单独证明早晚顺序。实际语料没有确认的版本边时，应返回空结果，后续目录版本试点另行确认。

图中的文件节点按内容 ID 标识，项目/版本关系也附在内容 ID 上。图工具标记 `meta.file_identity=content_id`，文件结果的 `path_role=verified_content_location` 表示这是一处已验证的内容位置；同内容有多个副本时，该位置可能不在项目根目录中。不得据此断言该路径所在目录属于项目，或把两个目录中的同内容副本判为不同版本。`read` 可用返回的路径和文件 ID 继续安全读取。

`map/project/versions/why` 使用单一只读索引快照和局部成员支撑验证，不导出全库。语义概览仅检查最多 4096 条语义节点元数据，超限明确标记不完整；每条候选关系的完整证据通过验证后才展示摘要。`why` 返回一条成立的解释，不枚举所有解释，也不保证这条路径全局置信度最高。结果上限和探索未完成分别报告。`locate` 保留原有元数据排名和别名核验行为，未加入该语义节点枚举限制。

明确删除或越界的文件不会作为有效命中；遇到临时 I/O 错误或无法检查的权限状态，则返回 `resource_unavailable` 不完整标记。没有核实额外结果时 `has_more=null`，不能把资源故障解释为不存在文件。`locate` 另记录 `unavailable_locations`，与已确认失效的 `stale_locations` 分开。

直接调用这个底层 ToolRegistry 时仍为 `tokens=null,token_count_method=not_measured`。实际 MCP 服务通过 MeteredRegistry 强制计量，不能从客户端参数关闭预算或日志；本机性能验收见下文 T11；其他环境应重新测量。


## MCP stdio 服务（T09）

在仓库中为当前 Python 安装服务所需的可选依赖，然后启动已存在的索引：

```bash
python -m pip install -e ".[mcp]"
atlas serve --db /absolute/path/to/atlas.sqlite
# 等价入口，便于客户端选择正确的 Python 环境：
python -m atlas serve --db /absolute/path/to/atlas.sqlite
```

服务通过标准输入/输出通信，由 MCP 客户端作为子进程启动；不监听网络端口。它只读取指定索引和原来登记的授权目录，并在独立 SQLite 日志中记录使用指标；不自动 scan/build，不接受客户端更换根目录或数据库路径。基础索引、CLI 与 ToolRegistry 仍可在未安装 MCP 额外依赖时运行；此时 serve 会向 stderr 提示安装方式并以非零状态退出。

下面是支持 `mcpServers` 配置格式的客户端示例。`command` 应指向安装了此项目和 MCP 依赖的 Python；安装后不要求客户端工作目录位于仓库中。

```json
{
  "mcpServers": {
    "atlas": {
      "command": "/absolute/path/to/python",
      "args": ["-m", "atlas", "serve", "--db", "/absolute/path/to/atlas.sqlite"]
    }
  }
}
```

本阶段使用官方 `mcp==2.3.0` 的 [低层 Server](https://py.sdk.modelcontextprotocol.io/advanced/low-level-server/)，保留七项工具的原始声明、输入/输出 schema、结构化内容与错误标记。协议发现/初始化、UTF-8 换行分帧及传输生命周期交由 SDK 处理。stdout 仅发送协议消息，诊断输出使用 stderr。

同一服务支持当前 SDK 的 `server/discover`（2026-07-28）和传统 `initialize → notifications/initialized`（2025-11-25）两种接入方式；客户端可以自动协商或使用 legacy 模式，见 [SDK 协议版本说明](https://py.sdk.modelcontextprotocol.io/protocol-versions/)。实际子进程验证覆盖两种接入方式。

`tools/list` 一次返回全部七项，未设置后续页；非空 cursor 是无效参数。`tools/call` 未知工具返回 JSON-RPC `-32602`；合法工具的非法业务参数、越权或不支持的读取格式，仍返回工具结果 `isError=true` 与 `error.code/message`。错误后同一会话仍能继续查询。SDK 可添加标准协议元信息，实际的 `content` JSON、`structuredContent` 和 `isError` 保持七工具约定。

文件检查在工作线程执行，同一服务进程最多一个工具查询同时进行，协议事件循环可以处理 ping 等通信。取消和退出不承诺强制中断操作系统中的阻塞 I/O；已开始的只读工作会完成并释放句柄。正常关闭 stdin 后服务退出；启动时索引或授权根不可用则向 stderr 报错并非零退出，不向 stdout 输出半条结果。

测试包含真实 stdio 子进程的传统握手、七工具调用、中文/emoji 路径及换行正文、错误恢复、授权拒绝和 EOF 退出。另用官方 SDK 客户端从工作树外运行安装后的 atlas 入口，核对新/旧协议的发现与实际语料调用。此处没有配置用户的全局客户端设置或自动启动长期后台服务。

服务现已接入下文 T10 的上下文预算与查询计量。本机性能验收见下文 T11；真实版本链仍需先确认候选。


## 上下文预算与查询日志（T10）

`atlas serve` 默认使用固定版 `tiktoken==0.14.0` 的 `o200k_base`，每次七工具结果合计最多 2,000 token。支持服务启动时指定 `--token-encoding cl100k_base` 和 `--token-limit 512..2000`。小组尚未冻结 W5 的目标模型，这是一项明确、可复现的分词口径，不是所有模型通用的计费数字。分词器参见 [tiktoken](https://github.com/openai/tiktoken)。

计量对象是 **`content` 全部文本 token 数，加上 `structuredContent` 的 canonical JSON token 数**。当前两份内容完全相同，因此会计两份；不会因为结构化与文本并存而漏掉一份。canonical JSON 使用 `ensure_ascii=False,sort_keys=True,separators=(",", ":"),allow_nan=False`。采用 `encode_ordinary`，文件里的特殊 token 字面量也作为普通数据。最终 `meta.tokens` 包含自身字段的开销并经重新分词校验；`token_encoding/token_limit/token_count_method/tokens_scope` 可供复核。

此预算不包含 JSON-RPC/SDK 的外层字段、工具声明、宿主附加提示、历史对话或模型输出；宿主只注入一份时成本会更低，自行改写/转义时须重新计量。它也不限制多次调用累计的会话上下文。W5 应记录真实模型与宿主的总输入消耗，不能直接将本日志当成模型账单。

超过预算时保留排名靠前的完整命中；路径、文件 ID、方向、证据链不会被切断。`read` 可以缩短 Unicode 正文前缀，`characters_returned/bytes_returned` 对应最终正文，`bytes_read` 仍表示实际读取的源字节。裁剪后 `status=incomplete,truncated=true`，追加 `token_budget`；确实省略了命中或正文时 `has_more=true`。即使所有结果都放不下，也不能把该空列表解释为无证据。最低预算可能省略全部证据链；极端情况下会精简诊断元数据并标记 `metadata_compacted`。错误仍保留 `error.code/isError`，错误消息的裁短另作标记。

日志默认在索引旁的 `<索引名去后缀>.query-log.sqlite`，可用 `--query-log` 指定。日志必须在语料目录外，不能覆盖索引或其 SQLite 伴随文件，也不能复用无关数据库。每条已执行的七工具调用（含业务参数错误、空结果）提交一行：

```sql
SELECT ts, tool, tokens, ms, encoding, status FROM query_log ORDER BY rowid;
```

`ts` 是 UTC ISO8601 写入时间。`tokens/encoding/status/ms` 与返回中的指标一致；`ms_scope=tool_execution` 表示参数校验与工具执行时间，延续 T08 的口径，**不含分词裁剪、日志写入、排队和传输**。下文 T11 单独测量客户端端到端时间。日志不保存查询词、参数、文件路径、正文或凭据。新进程继续追加，多个连接的提交通过 SQLite 事务串行化。

启动时日志不可用会报错退出；运行中日志写入失败返回 `query_log_unavailable` 和 `query_log=failed`，不伪装成成功或声称已记账。正常返回标记 `query_log=recorded`。JSON-RPC 错误、未知工具和握手/ping 不属于七工具结果，不写日志。取消请求可能在工作已经开始后发生，已执行并记账的调用不一定交付到客户端；该日志是执行记录，不是交付或计费审计。

首次使用编码需要从官方地址下载词表。可安装后预热，之后使用同一缓存离线运行；更换服务账户或 `TIKTOKEN_CACHE_DIR` 时需准备对应缓存。词表下载只获取固定编码数据，不发送语料内容。

```bash
python -m pip install -e ".[mcp]"
python -c "import tiktoken; tiktoken.get_encoding('o200k_base'); tiktoken.get_encoding('cl100k_base')"
atlas serve --db /path/to/atlas.sqlite --token-limit 2000 --query-log /path/to/query-log.sqlite
```

基础索引与旧 CLI 仍不依赖分词器，也不默认产生日志。需要与服务同样行为的 Python 调用，可组合 `TokenBudget`、`QueryLog` 与 `MeteredRegistry`；直接使用 `ToolRegistry` 是未计量的底层接口。

## 性能与稳定性验收（T11）

2026-12-13 在 Windows 11、Python 3.13.16、Intel Core Ultra 7 270K Plus（24逻辑处理器）、约47.5 GiB内存上，用现有6,244个文件位置/4,463个内容ID的索引完成实测。实际运行使用固定 MCP 2.3.0、tiktoken 0.14.0、默认 o200k_base 与2,000 token上限。原索引及服务源码指纹前后一致。

四组均调用真实 MCP `expand(hops=2)`，必须实际返回至少一个非种子文件及完整两跳证据；两项目和大类另核对同一条路线中的中间节点，不能以快速空答代替。每组独立进程首调1次，随后常驻服务各预热5次、正式交错200次，合计824次。单客户端 `await client.call_tool` 的完整往返为主计时，包含IPC、查询、分词、日志提交及SDK接收解析；计时后再做独立 token/schema/证据校验。

正式样本的端到端耗时如下，单位毫秒（nearest-rank分位数，各200次）：

| 场景 | p50 | p95 | p99 | 最大 |
|---|---:|---:|---:|---:|
| 项目A（9成员） | 10.70 | 13.77 | 13.98 | 14.37 |
| 项目B（4成员） | 8.54 | 10.61 | 11.06 | 11.30 |
| 文件类（3,280成员） | 79.69 | 107.90 | 123.37 | 133.27 |
| 默认混合关系 | 80.44 | 107.86 | 109.61 | 112.28 |

824次调用均低于500ms、均有两跳证明、均符合实际token上限，824条query_log逐项一致；没有删除慢样本或以重跑替换结果。新进程首调为13.42–84.61ms；启动/初始化另需约0.57–0.69秒，不纳入已启动服务的工具查询耗时。没有清空OS缓存，不把新进程称为磁盘冷缓存，不外推到不同硬件、并发、多轮Agent或5万文件规模。

结果均有明确的预算裁剪：两个项目受token上限限制；大文件类和默认混合查询达到1,000条边/200个位置检查的预算，并受结果数和token上限限制。大类的3,280是索引成员数，**不是每次都完整遍历的数量**。每次返回保留完整两跳证据，`incomplete/has_more/stop_reasons` 继续表示探索或输出未完整。

独立临时语料稳定性实验在同一MCP会话连续成功调用七工具200次，连同修改/删除、重复内容、越界、未知工具及日志锁冲突，共校验212个计量回包与211条有效日志。故意锁日志的一次失败不伪造记录，解锁后同会话恢复。日志锁等待约5.5秒后报错，说明**500ms是本次正常资源条件下的实测结果，并非故障情况下的硬截止**；操作系统阻塞I/O也不保证被强制中断。

### 在自己的环境复测

通用脚本 `scripts/benchmark_mcp.py` 使用已安装MCP extra的同一个Python启动服务。将下面的占位ID换成当前索引中已确认的文件和项目，并把场景JSON保留在本地：

```json
[
  {
    "label": "project_pair",
    "tool": "expand",
    "arguments": {"seeds": ["f:0000000000000001"], "hops": 2, "rel_types": ["IN_PROJECT"]},
    "expected": {"status": ["ok", "incomplete"], "min_hits": 2, "min_two_hop_proofs": 1,
                 "via_node": "p:00000001", "file_id": "f:0000000000000002"}
  }
]
```

```bash
python scripts/benchmark_mcp.py --db /local/atlas.sqlite --cases /private/cases.json --output /local/run-01.json --query-log /local/run-01.sqlite --repeats 200 --warmups 5
```

输出与日志路径必须是尚不存在的新路径，位于语料根外；不能覆盖索引、场景文件或已有报告。脚本只记录中性场景标签、耗时、计数、失败类别、预算原因及检查工作量，不保存查询参数、文件路径、正文或证据内容。每轮按JSON顺序交错；所有首调、预热和正式样本都保存。任何工具失败、校验失败、日志不匹配或单次耗时≥500ms均返回非零，不只看平均值或p95。`--threshold-ms` 可调整门槛，报告保留配置；公开CI自检使用宽松门槛以验证脚本行为，不能冒充CI机器的500ms性能验收。

基础索引测试不需要MCP extra；性能脚本与其端到端自检需要安装额外依赖。W5还须按冻结模型/任务集验证“明确文件名题完成率≥裸Agent”，这不属于上述文件服务延迟实验。

## 验证

`python -B -m unittest discover -s tests -p 'test_*.py' -v` 包含排序、中文路径、同内容多路径、失效结果补位、外部重扫、预算截断、文本读取的编码/预算/变化校验及旧 W2 接口兼容测试。真实语料查询检查与 W5 的 Agent 任务完成率评测是不同范围的验证。

## 上游整合

本阶段基于 main 的 W2/W3 修复继续开发：保留原子建库、扫描代次保护、版本歧义/环处理及 `query/export --current-only`。Windows 使用原生句柄访问，POSIX 使用目录描述符；完整文件身份通过 SQLite INTEGER/BLOB 无损保存，schema 版本仍为 1。

真实语料、索引、导出图和含实际路径的本地验证报告不提交到 Git。此分支仍是阶段成果，已提供七个工具与 `atlas serve`，实际 token 预算与查询日志已接入；本机 T11 性能与稳定性验收已完成，T12 交接包已提供；W5 对照评测与真实目录版本确认仍需分别推进。
