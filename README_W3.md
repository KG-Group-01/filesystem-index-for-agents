# W3 图关系与版本

W3 在 W2 的 SQLite 索引中构建版本族、项目归属和文件类。W4 可用现有的 `query` 查询这些边。版本边从旧文件指向新文件，所有新增边都带 schema 规定的证据。

## 使用

Python 需要 3.11 或以上版本。W4 接入了 Windows 原生文件后端，并保留 Linux/macOS 后端；无需 WSL。数据库记录本机目录身份，换机器后需要在新机器重新扫描。

```bash
python -m atlas scan --db atlas.sqlite --root /path/to/authorized-corpus
python -m atlas build --db atlas.sqlite > candidates.json
python -m atlas export --db atlas.sqlite > graph.json
python -m atlas query --db atlas.sqlite --rel NEXT_VERSION --rel IN_WORK --hops 2 <file-id>
```

如需人工确认项目，可准备 JSON 对象，例如 `{"课程作业/图谱": "知识图谱课程项目"}`，然后给 build 增加 `--project-roots projects.json`。路径以扫描根为基准。若扫描根本身就是一个项目，使用 `{".": "知识图谱课程项目"}`；只有精确的 `.` 表示根，不接受空字符串或 `./`。嵌套目录中更近的人工项目根或项目清单文件仍优先；同一个根同时有人工配置与清单文件时，使用人工名称和证据。此配置影响已扫描文件的项目归属和版本分组，不扩大扫描授权范围。build 的 JSON 包含候选列表，供人工复核。真实语料导出的图和候选会包含相对路径，应在组内授权范围使用。

## 推断与证据

- `IN_WORK` 按去掉显式数字版本号后的文件名、扩展名和作用域聚合。确认项目后可跨该项目的目录聚合，其余按同目录处理。多个版本族共用同一内容 ID 时，保留候选，避免冲突归属。
- `NEXT_VERSION` 根据数字顺序建立相邻边，例如 v2 早于 v10。同一版本号对应多个文件、同一内容 ID 对应多个版本号时，歧义段只保留候选。
- 即使一组只有一个内容 ID，只要它对应不同的归一化版本号（如 v1/v2），也会按版本号返回 `version_order` 候选。保留原 `rank`/`file_ids`，新增 `family`、`reasons` 和 `observations`；每条 observations 保存本版本号下所有实际路径与内容 ID，可按 family 关联各版本。`work_id=null` 表示本轮没有为该组建立可引用版本族，不代表数据库从未存在历史族节点；不会为填充候选 ID 创建占位族或自环。
- 同内容的 v1/v1.0 仍视为同一归一化版本号，不产生此类顺序歧义。正常多内容版本链与跨族歧义保护保持原规则，歧义段不会被跳过后补连成捷径。

- `IN_PROJECT` 使用人工配置或最近的项目清单文件，比如 pyproject.toml。项目依据不足或存在多个项目根时只给候选。
- `IN_CLASS` 将扩展名映射到八个固定文件类，证据记录实际观测的扩展名。当前实现用元数据推断，内容抽取暂缓。
- 重建在 W2 的一个事务中撤下旧的 W3 推断边并写入新结果。已有的其他来源边优先保留。导出通过 W2 的可见性检查读取整个图，用与查询相同的 nodes/edges JSON。
- 重建会在同一写入事务内检查版本环。与已有人工或其他来源关系共同成环的本次自动版本边，以及同批自动推断自身形成的环边，统一撤回并输出为 `version_conflict` 候选，保留完整拟写边及证据。处理不依赖提案顺序。已有人工关系不被自动删除；人工关系本身有环时，由统计如实报告。
- 版本冲突检查采用与 `stats` 一致的最近扫描快照：端点和全部证据引用必须有效。`file_snapshot()` 在同一只读事务中返回扫描代次和文件记录；`build` 写入时在取得写锁后复核该代次。期间如有新扫描提交，将抛出 `StaleGenerationError`，在改动图之前拒绝旧结果，提示重新运行 `atlas build`。不自动重试，也不增加或修改 schema。
- `apply_graph` 新增可选参数 `expected_generation`，必须是非负整数；省略时保持原人工写入方式。原 `iter_files()` 流式接口保留。该保护只针对同一索引的已提交扫描，不检测同代人工配置变化、同路径数据库替换或未重扫的磁盘变化。
- `build` 返回的 `edges` 是本次实际写入并保留的唯一边数，不包括被保护的其他来源同键边或撤回的版本冲突边。调用 `apply_graph(..., replace_evidence_prefix=...)` 也可取得 `{"edges": 数量, "candidates": [...]}`；不使用替换参数的人工写入仍返回 `None`。
- W3 评测与 W2 统计复用同一有向环算法，任意长度版本环的边均计为冲突；同一文件归属多个版本族时，相应 `IN_WORK` 边继续计入冲突。评测输入为 W3 的语义图，不含 `CONTAINS` 结构边。


## 当前视图与历史记录

节点失去全部有效成员后仍保留在数据库中，默认 `query` / `export` 继续返回符合原可见性规则的历史语义节点。W4 的当前项目列表、概览及按 ID 查询可显式使用：

```python
store.export(current_only=True)
store.query([project_id], hops=0, current_only=True)
```

```bash
python -m atlas export --db atlas.sqlite --current-only
python -m atlas query --db atlas.sqlite --current-only --hops 0 <project-id>
```

此视图只过滤没有当前文件支撑的 `work`、`project` 和 `file_class`。有效支撑来自 active 的 `IN_WORK`、`IN_PROJECT`、`IN_CLASS` 成员关系；项目和文件类可以通过当前版本族间接获得文件成员。文件必须通过查询时的路径与内容身份校验，证据中的文件/目录引用也须可见。一个版本族只剩一份有效文件时仍可显示；这不证明还有完整版本链。`session` 保持原来的历史访问记录语义。

成员边可以引用其目标自身；其他 `work`、`project`、`file_class` 证据引用必须有独立的当前成员支撑。仅靠历史实体互相引用无法使其变为当前。资格判断不受用户的关系过滤、跳数或种子顺序影响；用于证明资格的关系不会自动追加到返回子图。返回边的端点及证据引用均按同一当前视图校验。

该选项默认为 `False`，Python API 只接受布尔值；返回仍是原 `nodes` / `edges` 结构。过滤只发生在读取时，不删除节点、不改关系 active 状态，也不修改 schema 或默认 `stats` 口径。`stats` 仍基于最近提交的扫描并包括历史语义节点，因此不等于当前视图的节点数。

成员判断在一次查询的 SQLite 读快照中计算一次并复用文件可见性缓存；数据库读取一致不代表整个文件系统在查询期间冻结。首次需要判断语义节点时会检查全库成员关系，尚未据此宣称满足 W4 的两跳耗时验收；W4 整合后还需用真实语料测量。

## 验收

```bash
python -m atlas.w3_evaluate --seed 73 --projects 1000
python -m atlas.w3_evaluate --seed 73 --projects 1000 --w1-zips /path/to/zip-directory
```

详见 `w3-results.json`。51,960 条合成记录中，版本链方向准确率为 100%，版本相邻边召回率为 87.62%，版本相邻边精确率为 99.18%，项目归属微平均 F1 为 98.00%，带证据边占比为 100%，冲突边率为 0%。方向准确率以预测出的真值相邻文件对为分母，召回率计入缺失边。项目指标受合成数据中项目清单文件的覆盖率影响。

四个 W1 压缩包共 847 个文件、799 个唯一内容 ID。当前规则生成了 801 条文件分类边，未确认项目或版本链。这个冒烟测试从 ZIP 读取路径和内容指纹，输出汇总计数。

在 Windows 上使用扫描记录夹具验证了实际 W2 SQLite 写入、查询、重复建图、人工边保留、失效处理及完整导出。main 的 W2/W3 底座已在 Linux/macOS、Python 3.11/3.13 四组 CI 中通过真实扫描端到端验收。W4 后端整合使用同一组测试，并加入 Windows 平台。

## 版本关系回归检查

```bash
python -B -m unittest discover -s tests -p 'test_*.py' -v
```

测试用真实 SQLite 事务及合成的已扫描文件状态验证版本纠正、环统计、重复建图、扫描代次交错和回滚；Windows 只在测试导入阶段临时补齐 POSIX 常量。这不属于 POSIX 扫描端到端验收。

## 目录版本候选（T14）

`atlas version-candidates`依据显式范围、两个版本目录与包内路径白名单输出候选，保持现有build和项目识别规则。使用与错误语义见[README_DIRECTORY_VERSIONS.md](README_DIRECTORY_VERSIONS.md)。它不会创建项目、作品或版本边。
