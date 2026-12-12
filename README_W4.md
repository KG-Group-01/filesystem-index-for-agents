# W4 开发进度：locate、read 与图检索

当前完成文件名/路径检索、受限文本读取、两跳图扩展及混合排序，可通过命令行或 Python API 使用。原有 W2 `GraphStore.locate(relative_path)` 的精确定位语义保持不变。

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

MCP 服务、统一上下文预算、实际 token 计量和 `query_log` 将在后续阶段接入。当前 `meta.tokens=null`、`token_count_method=not_measured`，不将估算值当作已测 token，也不声称已经满足 2k token 的完整验收。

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
| `tokens` / `token_count_method` / `ms` | 暂为 `null` / `not_measured`，以及函数内部耗时 |

`max_bytes` 必须是 1–65,536 的整数，`max_chars` 必须是 1–16,000 的整数，Python 布尔值不作为整数接受。源文件读取使用无缓冲的限量调用，不为判断截断多读一个字节，也不触发全文件哈希；系统缓存和磁盘块大小不计入应用层字节预算。内存中仅保留受限前缀。截断位置落在多字节字符中间时不返回半个字符；真实 EOF 处存在不完整字符则返回编码错误。字符上限按 Unicode 码点计，保留原换行；UTF-8 BOM 不进入正文。空文本文件是成功结果。

PDF、Office、图片、压缩包等不作文本提取。未支持的扩展名、已识别的二进制文件头或非文本控制字符返回 `unsupported_format`；识别到 UTF-16/UTF-32 BOM 或无效 UTF-8 时返回 `unsupported_encoding`。错误结果是 `hits=[]`，另有 `error.code/message`，不附带部分正文，CLI 输出 JSON 并以 1 退出。格式和编码识别只检查实际读取的前缀；错误结果的 `truncated=false` 不表示全文已读取或可解码。

### 授权与新鲜度

只读取授权根内、未排除且仍有效的索引位置，不跟随符号链接/重解析点。读取采用同一索引快照和安全文件句柄，要求设备、文件身份、大小、mtime、ctime 均与索引一致，并在读取后核对句柄、路径和根目录。读取过程发现变化时，不返回已读正文。

新 `read` 的校验比旧二进制接口更保守：即便只是 ctime 等元数据变化，也要求重新扫描；这样避免旧接口为确认内容未变而全量重新计算哈希。旧 `open_file` 保留原有兼容行为。路径越界、被排除、未索引、失效或预期文件 ID 不匹配，会抛出 `ScopeError`；非法参数抛出 `ValueError`。CLI 沿用 `atlas` 的 stderr 错误信息和非零退出状态。

CLI 的 JSON 使用 ASCII 转义，确保 Windows 的 GBK 等管道也能输出中文与 emoji；JSON 解析后会还原原文。这里是文本读取 API 和 CLI，尚未注册为 MCP 工具。统一 token 预算、查询日志和 `atlas serve` 仍待后续完成。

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

这些是查询工作量边界，不是操作系统 I/O 的实时截止承诺。两跳 <500ms 仍需按正式验收环境测量，不能仅由预算参数推出。`tokens` 仍为 `null`，MCP 封装与统一 token 预算、查询日志仍在后续任务中。

## 验证

`python -B -m unittest discover -s tests -p 'test_*.py' -v` 包含排序、中文路径、同内容多路径、失效结果补位、外部重扫、预算截断、文本读取的编码/预算/变化校验及旧 W2 接口兼容测试。真实语料查询检查与 W5 的 Agent 任务完成率评测是不同范围的验证。

## 上游整合

本阶段基于 main 的 W2/W3 修复继续开发：保留原子建库、扫描代次保护、版本歧义/环处理及 `query/export --current-only`。Windows 使用原生句柄访问，POSIX 使用目录描述符；完整文件身份通过 SQLite INTEGER/BLOB 无损保存，schema 版本仍为 1。

真实语料、索引、导出图和含实际路径的本地验证报告不提交到 Git。此分支仍是阶段成果，尚未提供 `atlas serve` 或完整 MCP 工具。
