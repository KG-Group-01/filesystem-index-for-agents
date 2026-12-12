#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anonymize.py — 文本/路径脱敏工具（W1 数据与采集）

用于处理**真实语料**进入 benchmark、报告、演示等公开材料前的脱敏：
人名 → 代号（P1/P2…），机构 → 代号（ORG_1…），大学 → 代号（U1…），
绝对路径 → <HOME>/…，邮箱/手机号/学号 → 占位符。

三层配合（项目约定）：
1. 合成语料：gen.py 从源头用虚构代名，无需本工具；
2. 真实语料的题目与报告样例：用本工具脱敏；
3. 文件名层面的真实姓名（如"李佳柔开题报告.docx"）：把真实名字加入
   词表文件后，用 --paths 模式对路径/文件名同样生效。

用法：
    # 准备词表 mapping.json：{"张三": "P1", "李四": "P2", "XX公司": "ORG_1"}
    python anonymize.py input.txt --mapping mapping.json
    python anonymize.py --paths "家庭/李佳柔开题报告.docx" --mapping mapping.json
    python anonymize.py input.txt --rules --mapping mapping.json   # 加规则检测兜底

输出：<input>.anonymized + mapping_additions.json（规则检测新发现的词，供人工复核后并入词表）
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

# 规则检测模式（无词表时的兜底，命中后生成代号并记入 mapping_additions）
RULE_ORG = re.compile(r"[\u4e00-\u9fa5A-Za-z0-9]{2,12}(?:有限公司|集团|科技|研究院|实验室|银行|咨询|事务所)")
RULE_UNI = re.compile(r"[\u4e00-\u9fa5]{2,6}(?:大学|学院)")
RULE_PHONE = re.compile(r"1[3-9]\d{9}")
RULE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
RULE_ID = re.compile(r"\b\d{6,18}\b")          # 学号/工号/证件号（粗规则，谨慎）
RULE_HOME = re.compile(r"(?:/Users|/home)/[^/\s\"'`]+")  # 真实家目录路径


def load_mapping(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def anonymize(text, mapping, use_rules):
    additions = {}
    # 1) 词表替换（长词优先，避免子串误替换）
    for word in sorted(mapping, key=len, reverse=True):
        text = text.replace(word, mapping[word])

    if use_rules:
        counters = {"ORG": 0, "U": 0, "PHONE": 0, "EMAIL": 0, "ID": 0, "HOME": 0}

        def sub(cls, counter, fmt):
            def _repl(m):
                key = m.group(0)
                if key not in additions:
                    counters[cls] += 1
                    additions[key] = fmt.format(counters[cls])
                return additions[key]
            return _repl

        text = RULE_ORG.sub(sub("ORG", "ORG", "ORG_{}"), text)
        text = RULE_UNI.sub(sub("U", "U", "U{}"), text)
        text = RULE_PHONE.sub(lambda m: "PHONE", text)
        text = RULE_EMAIL.sub(lambda m: "EMAIL", text)
        text = RULE_ID.sub(lambda m: "ID_" + m.group(0)[:3], text)
        text = RULE_HOME.sub(lambda m: "<HOME>" + m.group(0)[len(m.group(0).split("/")[1]) + 1:], text)
    return text, additions


def main():
    ap = argparse.ArgumentParser(description="文本/路径脱敏")
    ap.add_argument("input", help="输入文本文件，或用 --paths 直接给路径字符串")
    ap.add_argument("--mapping", default=None, help="词表 JSON：{真实词: 代号}")
    ap.add_argument("--rules", action="store_true", help="启用规则检测兜底")
    ap.add_argument("--paths", action="store_true", help="输入是路径而非文件")
    a = ap.parse_args()

    mapping = load_mapping(a.mapping)
    raw = a.input if a.paths else open(a.input, encoding="utf-8").read()
    out_text, additions = anonymize(raw, mapping, a.rules)

    if a.paths:
        print(out_text)
    else:
        out_file = str(Path(a.input)) + ".anonymized"
        with open(out_file, "w", encoding="utf-8") as f:
            f.write(out_text)
        print(f"已脱敏 → {out_file}")
    if additions:
        with open("mapping_additions.json", "w", encoding="utf-8") as f:
            json.dump(additions, f, ensure_ascii=False, indent=2)
        print(f"规则新发现 {len(additions)} 个词 → mapping_additions.json（人工复核后并入词表）")
    print(f"词表条目：{len(mapping)}")


if __name__ == "__main__":
    main()
