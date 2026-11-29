# filesystem-index-for-agents · 分支 `李佳柔_w1`

> W1 数据与采集交付 · 2026-11-29
> 本分支内容：真实语料（5 个子目录）+ mtime 清单 + benchmark 任务集（46 题）+ 配套脚本

---

## 一、这个分支是什么

知识图谱课程项目（选题一：帮助 Agent 的全 PC 文件管理记忆系统）的 **W1 数据交付**。包含三类内容：

1. **语料**：`w1_知识图谱数据/` 下的真实文件，共 **921 个 / 1.30 GB**；
2. **mtime 清单**：`mtime_manifest.json`，记录全部 921 个文件的修改时间与大小；
3. **benchmark**：`benchmark/tasks.json`，46 道文件定位任务（含答案），供 W5 评测使用。

---

## 二、目录结构

```
李佳柔_w1/
├── w1_知识图谱数据/          # 语料（见下方"数据获取"，从 Releases 下载解压）
├── mtime_manifest.json       # 全部文件的 mtime + size 清单
├── benchmark/
│   └── tasks.json            # 46 题任务集（含 real_roots 路径映射）
├── corpus/
│   ├── scope.json            # 语料登记（授权目录、统计量）
│   ├── stat_scope.py         # 目录统计脚本（新目录登记时复用）
│   ├── pack_contribute.py    # 语料打包脚本（补充语料时复用）
│   └── anonymize.py          # 脱敏工具（报告公开发布时可选使用）
└── README.md                 # 本文件
```

---

## 三、语料说明

| 子目录 | 文件数 | 内容 |
|---|---|---|
| 本科 | 582 | 大二至大四各学期课程（Matlab、数据挖掘、计量、金融风险、固收等）+ 比赛材料（美赛、市调、ESG） |
| 实习 | 138 | 东北证券实习：底稿、公司点评、军工策略写作等，含 8 个业务子目录 |
| MedicalGPT | 110 | 医疗大模型项目：训练脚本、文档、数据样例 |
| 数据清洗 | 56 | jsonl/json 数据文件 + 训练/清洗脚本 |
| 实习1 | 34 | 论文研读（爬虫主题）+ deep research 材料 |

**口径**：
- 全部为真实个人文件，已获所有者授权组内使用；
- 语料含真实姓名文件（如部分作业署名），仅供组内课程使用，**不对外公开发布**。

## 数据获取（重要：数据不在 git 仓库中）

为避免仓库膨胀影响 clone 速度，语料以 **4 个独立 zip** 发布在 GitHub Releases（tag `w1-data-v1`）。
四个包共用同一顶层目录 `w1_知识图谱数据/`，**全部解压到仓库根目录即可自动合并，无需合并命令**。

| 压缩包 | 内容 | 大小 |
|---|---|---|
| `w1_data_part1.zip` | 本科/比赛、本科/大二上 | 363 MB |
| `w1_data_part2.zip` | 本科/大三上、大二下、大三下 | 294 MB |
| `w1_data_part3.zip` | 本科/暑课、大四上、选课、实习 | 337 MB |
| `w1_data_part4.zip` | 数据清洗、MedicalGPT、实习1 | 74 MB |

解压后共 **847 个文件**（不含 MedicalGPT 的 `.git` 目录），顶层为 `w1_知识图谱数据/`，与 `mtime_manifest.json` 中的路径一一对应。

> 中文文件名已按 UTF-8 编码打包，Windows 解压不会乱码。
> 解压后务必先跑第四节 mtime 恢复脚本，再建索引。

## 四、mtime 清单的用途与恢复

文件系统的修改时间（mtime）是版本链构建的核心证据（判断 v2 是否晚于 v1）。git 不保留 mtime，因此单独记录在 `mtime_manifest.json`：

```json
{"generated_at": "2026-11-29T00:xx:xx",
 "files": [{"p": "本科/大三上/金融计算与模拟/momentum strategies(1).pdf",
            "mtime": 1750000000, "size": 123456}, ...]}
```

- `p`：相对 `w1_知识图谱数据/` 的路径；`mtime`：Unix 时间戳（秒）；`size`：字节数。
- **恢复方法**（clone 后把 mtime 写回文件系统）：

```bash
python3 - <<'EOF'
import json, os
m = json.load(open("mtime_manifest.json"))
root = "w1_知识图谱数据"
n = 0
for f in m["files"]:
    p = os.path.join(root, f["p"])
    if os.path.exists(p):
        os.utime(p, (f["mtime"], f["mtime"]))
        n += 1
print(f"已恢复 {n} 个文件的 mtime")
EOF
```

---

## 五、benchmark 使用说明

`benchmark/tasks.json` 共 **46 题**，六大类：

| 类型 | 题数 | 测什么 |
|---|---|---|
| c 最新版本 | 11 | 版本链：v(1)/(2)/final/编号族中谁最新 |
| d 项目归属 | 20 | 同名跨目录、课程/项目归属（含目录级判分题） |
| b 模糊描述 | 6 | 按主题/学期/项目汇总定位 |
| a 明确文件名 | 4 | 按文件名直接定位 |
| f 无答案 | 5 | 拒答能力：语料中不存在，答"没有"才算对 |

**字段约定**：
- `answer_files`：正确答案的绝对路径列表（多文件的题全部命中才算对；带 `answer_dir` 的题按目录命中判分）；
- `checked: false`：答案由辅助脚本从文件系统实查生成，**交付后需人工复核**，通过后改为 `true`；
- `has_answer: false`（f 类）：无答案题，**单列拒答指标，不计入总准确率**；
- `real_roots`：路径映射，评测机路径不同时按此替换前缀。

---

## 六、给下游任务的交接要点

| 任务 | 使用方式 |
|---|---|
| W2 索引后端 | 以 `w1_知识图谱数据/` 为扫描根；先跑 mtime 恢复，再扫描建库 |
| W3 图关系 | 判分真值 = benchmark 人工复核答案 + 目录结构天然真值 |
| W5 评测 | 直接使用 `benchmark/tasks.json`；裸 Agent 基线在本分支语料上跑 |
| W6 报告 | 语料规模：921 文件 / 1.30 GB；公开材料如需脱敏用 `anonymize.py` |

---

## 七、复现与自查

```bash
# 1) 恢复 mtime（必须，在建索引之前）
python3 - <<'EOF'
（见第四节恢复脚本）
EOF

# 2) 验证语料规模
find w1_知识图谱数据 -type f | wc -l      # 应为 921

# 3) 验证 benchmark 答案存在性
python3 - <<'EOF'
import json, os
t = json.load(open("benchmark/tasks.json"))
miss = [p for x in t["tasks"] if x.get("has_answer", True)
        for p in x["answer_files"] if not os.path.exists(p)]
print("缺失答案:", len(miss))
EOF
```
