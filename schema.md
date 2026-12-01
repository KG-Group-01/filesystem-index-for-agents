# W2 文件图 Schema v1

此版本供 W3 写图、W4 查图和 W5 对齐 ID。W2 后端按此契约实现，组内验收由 W3 确认。一个 SQLite 索引对应一个操作者授权的扫描根。下文的路径均为该根下的相对路径，使用 `/`，根目录记为 `.`。

## 节点和 ID

| `type` | ID | 命名和属性 |
| --- | --- | --- |
| `file` | `f:` + 文件字节 SHA-1 的前 16 位小写十六进制 | `name` 取当前可见位置中字典序首条的文件名。 `props.locations` 为按路径排序的 `{path,size,mtime_ns}` 数组。大小为字节，时间为 Unix 纳秒。 |
| `directory` | `d:` + 相对路径的 UTF-8 字节 SHA-1 的前 12 位 | 保留扫描所得路径拼写和大小写。 `props.path` 为该相对路径。目录改名产生新目录 ID。 |
| `work` | `w:` + 版本族名的 UTF-8 字节 SHA-1 的前 12 位 | 族名先去两端空白，再做 Unicode NFC 规范化。W3 为不同项目中的同名族分配不同的族名。 |
| `project` | `p:` + UUID 去连字符后的前 8 位小写十六进制 | 由 W3 分配并保存完整 UUID，保证重建时复用，注册时避免短 ID 重复。 |
| `file_class` | `c:` + 4 位补零十进制序号 | 序号由文件类登记表分配。 |
| `session` | `s:` + 6 位补零十进制序号 | 序号由会话生产方分配。 |

扫描器维护文件和目录。W3 创建其余类型的节点，提交 `id/type/name/props`，其中 `props` 为 JSON 对象。根相对 ID 在同一索引内使用。扫描器保留完整文件指纹并检查截断碰撞，也检查目录 ID 与原路径的一致性。

字节相同的文件共用一个文件 ID，各自保留路径、大小和时间。移动或改名后重扫会更新位置并保留语义边。内容变更会产生新的文件 ID。路径消失会置为失效，历史文件节点和语义边继续保留。原内容在授权范围内重新出现后，同一个 ID 的有效关系可以再次查到。

## 边、证据与置信度

一条边由 `(src,rel,dst)` 唯一标识。节点类型和证据种类由写入接口校验，证据引用须为库内节点 ID。语义边的 `evidence` 至少有一项，每项含 `kind`、非空的 `refs` 数组和可选的 `detail` 短说明。内容判断和证据的真实性由关系生产方负责。证据说明和节点属性使用组内可共享信息，文件位置使用扫描所得的相对路径。建议涉及路径、修改时间或文本片段的证据说明由 W3 记录实际观察值。

| `rel` | 起点 → 终点 | 证据要求 |
| --- | --- | --- |
| `CONTAINS` | 目录 → 直接子目录或文件 | 扫描器从实际位置生成 `filesystem` 证据，附可见的 `paths`。同一目录中的同内容副本共用一条包含边，证据列出这些位置。 |
| `NEXT_VERSION` | 较早文件 → 较晚文件 | `filename` 版本号、`mtime` 时间顺序、`content` 内容差异或 `manual` 人工确认。 |
| `IN_WORK` | 文件 → 版本族 | `filename` 名称规则、`content` 内容依据或 `manual` 确认。 |
| `IN_PROJECT` | 文件或版本族 → 项目 | `path` 目录依据、`content` 文档内容或 `manual` 确认。 |
| `IN_CLASS` | 文件或版本族 → 文件类 | `extension`、`path`、`content` 或 `manual` 分类依据。 |
| `SIMILAR_TO` | 文件 → 文件 | `filename`、`content` 或 `manual` 相似依据。写一条边即可供双向扩展。 |
| `REFERENCES` | 引用文件 → 被引用文件 | `content` 引用位置或 `manual` 确认。 |
| `ACCESSED_IN` | 文件 → 会话 | `event` 访问记录或 `manual` 确认。 |

`confidence` 为 0 到 1 的有限数值，表达关系生产方对这条边的判断强度。扫描器直接验证的包含关系取 1。语义边由 W3 按规则或人工核验结果打分，低置信边的统计阈值为 `confidence < 0.5`。

## 读写与失效

- `GraphStore.apply_graph(nodes=..., edges=..., invalidate=...)` 在同一个事务中写入节点和边。对同一个键重试会更新该记录。 `invalidate` 传入 `(src,rel,dst)` 三元组，保留记录并撤下关系。扫描器独立管理 `CONTAINS`。
- `GraphStore.iter_files()` 遍历当前可见的文件位置，每条包含 `file_id/path/size/mtime_ns`。 `locate(relative_path)` 将已索引的文件位置解析为 ID。 `open_file(relative_path)` 返回只读二进制流，由调用方关闭。
- `GraphStore.query(seeds, rel_types, hops)` 从可见种子出发，按关系类型做最多指定跳数的广度优先搜索。扩展可沿任一方向，返回的 `src` 和 `dst` 保持边的原方向。 `rel_types=None` 选全部，空集合选零条边，`hops=0` 只取可见种子。返回遍历中经过的边，已经到达最远一层的节点无需再展开。节点和边去重并稳定排序。未知或失效种子省略。若端点或证据引用不可见，对应边省略。

```json
{
  "nodes": [
    {"id":"p:7f3a9c2d","type":"project","name":"课程项目","props":{}},
    {"id":"w:ab12cd34ef56","type":"work","name":"调研报告","props":{}}
  ],
  "edges": [
    {
      "src":"w:ab12cd34ef56",
      "rel":"IN_PROJECT",
      "dst":"p:7f3a9c2d",
      "confidence":0.9,
      "evidence":[{"kind":"manual","refs":["w:ab12cd34ef56","p:7f3a9c2d"],"detail":"组内确认归属"}]
    }
  ]
}
```

## 扫描范围和统计

首次索引时指定已授权根目录，索引建立后固定根的路径、设备和 inode，以及排除规则。`--exclude` 可重复。含 `/` 的规则按根相对路径匹配，其他规则按路径组件匹配。默认排除 `.git` 和 `.DS_Store`。扫描跳过符号链接、特殊文件和无法以 UTF-8 表示的名称。路径参数使用相对路径，拒绝绝对路径、父目录跳转和反斜线。查询和文件读取会复查当前可见性，忽略移走、替换或已失效的文件位置，并拒绝在扫描根或路径组件中跟随符号链接。仅变更时间 `ctime` 不同时，会复核完整内容指纹。

`atlas stats` 按最近成功提交的扫描和图写入统计。两次扫描之间文件系统发生变化时，查询会先隐藏无效位置，统计在下一次成功扫描后反映变化。

| 指标 | 定义 |
| --- | --- |
| `files` / `file_nodes` / `nodes` | 有效文件位置数 / 有效去重文件数 / 全部有效节点数。 |
| `edges` | 当前快照中有效的包含边和语义边数，语义边的端点和证据引用均须可见。 |
| `index_bytes` | SQLite 主库页数乘以页大小，包含失效记录和预留页。 |
| `isolated_node_rate` | 无有效入边或出边的节点数 ÷ 有效节点数。 |
| `conflict_edge_rate` | 落在有向版本环中的 `NEXT_VERSION` 边，加上同一文件归属多个版本族时的各条 `IN_WORK` 边，除以有效语义边数。 |
| `low_confidence_edge_rate` | 低置信边数 ÷ 有效边数。 |

比率在分母为 0 时取 0。
