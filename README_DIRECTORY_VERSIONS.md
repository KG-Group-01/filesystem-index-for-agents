# T14：目录版本候选

目录中存在版本号而文件名没有版本号时，可在现有索引上运行只读候选检查。首版要求显式指定共同比较范围、恰好两个版本目录和最多32条完整包内路径；每条路径单独核验两个端点。输出供人复核，不写入项目、版本族、版本边，不调用scan/build，也不会修改W3的文件名规则或最近项目根规则。

## 使用

在本分支源码根安装基础包 `python -m pip install -e .`，无需MCP可选依赖，然后运行：

```sh
python -X utf8 -m atlas version-candidates --db /path/to/atlas.sqlite --config examples/matplotlib-directory-versions.json
```

仓库示例配置限定三条Matplotlib路径。`root`相对于索引授权的语料根；这里的root仅是比较范围，不等于已确认或已写入的图项目。文件实际地址是`root/版本目录/包内路径`。如果自己的语料布局不同，应修改显式配置，不能只替换文件名后跨采集包拼接。

```json
{
  "schema": "atlas-directory-version-scope-v1",
  "root": "demo/matplotlib",
  "versions": ["3.8.0", "3.11.1"],
  "paths": ["matplotlib/layout_engine.py"],
  "exclude_prefixes": ["matplotlib/backends/web_backend"]
}
```

配置只接受上述键；`exclude_prefixes`可以省略。路径使用规范的POSIX相对写法，保留大小写和完整层级，不接受绝对路径、反斜杠、`..`或隐式归一化。比较根可用精确的`.`；白名单必须是文件路径。`.dist-info`组件禁止进入白名单；白名单与排除前缀重叠会报配置错误。前缀按路径组件匹配，不会误排除仅名称相近的兄弟目录。CLI配置最多64KiB，拒绝重复JSON键。

版本标签仅接受有界的ASCII数字段，如3.8.0和3.11.1；按数字比较而非字典序。首版恰好两个标签，必须归一化为不同的版本号；1与1.0不能作为两端。候选先后仅表示所选两个已观测版本，不证明其为相邻正式发行或直接源代码修订。

## 结果与退出码

每个白名单路径产生一条记录，保留比较范围、扫描代次、两边原始路径与版本、数字rank、现有file_id、大小、实读SHA-256、索引别名及项目边界。结果不包含文件正文。它不会自行查询网络或把目录名证明成官方发行版本，外部来源需要单独复核。

| 每项status | 含义 | proposed_order |
|---|---|---|
| `candidate` | 两端内容验证通过、互不相同，未发现所检查的别名或项目冲突 | 提供旧/新file_id，仍待人复核 |
| `ambiguous` | 内容相同，或者存在跨路径/范围别名及项目边界冲突 | 不提供 |
| `incomplete` | 端点缺失、变更、不可读取、超过字节上限，或扫描/索引状态改变 | 不提供 |

完整的候选/歧义报告退出0；顶层`status=incomplete`时仍输出JSON，退出1。配置或数据库错误在stderr报告并退出非零；不能安全访问的端点则以`unavailable`写入不完整报告。脚本应同时读取退出码、顶层状态和各项状态，不能把退出0解释为全部候选都可写边。

默认每端最多读取1MiB，可用`--max-file-bytes`设置1至16MiB。超限端点不会被当成完整摘要；读取严格绑定现有索引身份和签名，前后检查并重验路径，实读SHA-1必须与索引完整摘要一致。候选提取不会为恢复失效端点主动扫描或改库，遇到变更应由调用方更新索引后重跑。

## 保守的边界检查

- 按完整包内路径比较，不能只按basename。内容ID在索引中若还有其他路径族、比较范围外或未选版本的活动位置，会报告冲突。即使别名文件已经删除，只要索引仍将其标为active，也不会静默忽略，应先重扫清理过期记录。
- 根下更深的项目标记，或者已有IN_PROJECT归属与比较根不同，会阻止产生proposed_order。现有项目缺少可判定root时也保守报告冲突。未发现项目边不等于已经证明项目归属。
- 两个版本文件字节相同会保留歧义/重复观察，绝不会生成内容节点指向自身的版本候选。
- 查询只读快照并在返回前重新检查扫描及索引配置。输出是截至检查时点的报告；后续文件、扫描或图变化仍可能使它过期，未来真正写图必须重新验证身份、代次、项目归属及环冲突。

T13的Matplotlib比较中，旧版web_backend存在更深的package.json，部分资源也共用内容ID。因此示例仅选择三条已经人工取证的源码路径，不批量应用整个Matplotlib人工项目根。报告里的`graph_edges_written=0`和`project_configuration_applied=false`明确区分候选提取与正式建图。

本功能提供Python函数`atlas.directory_versions.collect_directory_candidates(store, config, max_file_bytes=...)`和CLI入口，保持W4现有七个MCP工具及其schema不变。实际候选报告含语料相对路径和内容ID，应保存在获授权的本地位置。shell重定向会由shell创建或覆盖文件，请自行选择新的语料外路径。
