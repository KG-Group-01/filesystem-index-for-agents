# T15：真实目录版本的隔离图验收

T14 的 `atlas version-candidates` 只读核验候选。本脚本把事先核验过来源的少量候选放入一个新的索引副本，通过真实 MCP 调用检查版本链。原索引继续保持原样；这个副本用于验收，不会自动成为正式图。

## 输入和运行

目录试点需要包含 [PR #8](https://github.com/KG-Group-01/filesystem-index-for-agents/pull/8) 的 `codex/w4-directory-candidates` 分支；PR #7 的核心服务分支不包含本脚本。在该仓库根目录按 [W4_HANDOFF.md](W4_HANDOFF.md) 安装带 MCP 依赖的版本并准备分词缓存，记录 `git rev-parse HEAD`，再运行：

```sh
python -X utf8 scripts/validate_directory_pilot.py --db "/path/to/atlas.sqlite" --config "examples/matplotlib-directory-versions.json" --manifest "/path/to/confirmed-samples.json" --output "/path/to/new-pilot-run"
```

`--output` 必须是尚不存在、位于语料根外的新目录。使用同一台机器、同一个授权语料根；换机后须先重新扫描建库。输入来源清单和生成报告可含真实相对路径与内容 ID，请保存在获授权的本地目录。

来源清单沿用 T13 的 `samples` 格式：每组包含 `inner_path`、`earlier`、`later`；端点包含 `path/file_id/sha256/size/version_label` 和事先核验的 `upstream_commit/upstream_url` 等来源记录。它是另行核验并保留在本地的材料，不是 T14 的候选 JSON，也不是合成演示生成的 `benchmark-cases.json`；公开仓库不附带真实清单。当前示例限三条完整包内路径，比较 3.8.0 和 3.11.1。目录名称本身不能证明发行身份；脚本只复核当前文件与给定清单的一致性，不会联网替你确认上游发行来源。

使用已核验的原始 T13 清单，保留顶层 `project_scope_root/files_verified/samples`、每组 `release_identity_and_order_verified=true`，以及每端的 `inner_path/upstream_git_blob_sha1/live_bytes_match_upstream=true`。这些布尔声明是输入证据的一部分，不是脚本代替来源取证的凭据。

所选文件不能已经参与其他活动的 `IN_WORK/NEXT_VERSION`；拟新增节点和边键也不能已存在，包括同键的失效边。其他文件的版本关系可以存在，但组合后的活动版本图须无环。前置检查不通过时退出非零；失败时可能已经留下新的验收目录，请保留诊断，重跑换一个新目录。

## 验证过程

1. 以只读方式打开源库，备份到新建目录中的工作副本。
2. 在副本上重新执行 T14，逐项比较两端路径、版本、内容 ID、完整摘要与大小。歧义或不完整结果不能继续写图。
3. 为每条包内路径建立一个独立版本族，添加两个 `IN_WORK` 和一个 `NEXT_VERSION`。预先检查已有节点、边键、版本归属和环，保持现有 ID 生成约定。
4. 对 schema v1 的 `config/nodes/files/directories/locations/edges` 六张表全部行逐项比对：只允许新增本次版本族和上述三条边，原有项目归属及其他记录保持不变。
5. 通过官方 MCP 客户端验证版本双向查询、方向解释及经版本族的两跳扩展；同时检查无关系反例、两份回包 token 总数和查询日志。

版本边的含义是两个已观测发行快照的先后，不表示相邻正式发行或直接代码修订。证据明确标记隔离试点，并引用本地来源记录。脚本不设置人工项目根，不修改 `IN_PROJECT`；W3 的全根项目边界仍需单独对齐。

当前三组配置预期新增 **3 个版本族、6 条成员边、3 条版本边**，执行 **15 次 MCP 调用并核对 15 行日志**。输出 `results/summary.json` 为验收摘要，`results/calls.json` 和 `results/query-log.json` 保留完整响应与计量。`provenance/` 保存原始清单、配置及新采集的候选；`atlas-pilot.sqlite` 是试点副本，`mcp-client.json` 指向该副本和独立日志。配置含本机路径，换机时重新生成。

## 交给 W5 的边界

成功报告证明服务能读取这些试点关系，并正确给出方向、证据和计量。使用原始索引时，仍应按其实际图内容回答；不能引用试点副本的三条边作为原索引统计。

W5 若选用这个副本，应在正式实验前明确冻结该图快照、证据来源及题目真值。三组试点不是独立评测集，也不证明完成率、图增益或消融结论。W4 的七工具服务、公开合成演示、接口与日志说明见 [W4_HANDOFF.md](W4_HANDOFF.md)。
