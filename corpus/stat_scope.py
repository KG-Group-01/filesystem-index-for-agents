#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stat_scope.py — 组员目录统计工具（知识图谱课程 · W1 数据与采集）

用途：统计你电脑上授权目录的文件规模，生成 scope_entry.json 交给 W1 负责人。
隐私保证：只统计数量和大小，**不读取文件内容、不输出任何文件名**。

用法（Windows / macOS / Linux 通用，需 Python 3.8+）：
    python stat_scope.py --owner 你的名字 目录1 [目录2 ...] [--exclude 关键词 ...]

示例：
    python stat_scope.py --owner 张三 "D:\\学习" "D:\\Projects" --exclude 私人 照片
    python stat_scope.py --owner 李四 ~/Documents ~/Desktop/课程 --exclude 实习材料

输出：当前目录下 scope_entry.json（发给 W1 负责人即可）
"""

import argparse
import json
import os
import platform
import socket
import sys
import time
from collections import Counter

# 内置排除：任何路径片段包含这些词即跳过（前缀式匹配）
BUILTIN_EXCLUDE_PARTS = [
    ".git", "node_modules", "__pycache__", ".venv", "venv", "site-packages",
    ".cache", ".Trash", "Caches", ".conda", ".npm", ".cargo", ".rustup",
    ".ipynb_checkpoints", ".idea", ".vscode", "Library", "AppData",
]
# 内置排除后缀：这类文件不计数
BUILTIN_EXCLUDE_SUFFIX = (
    ".pyc", ".pyo", ".so", ".dylib", ".o", ".a", ".lock", ".tmp", ".log",
    ".class", ".DS_Store", ".bak", ".swp", ".ini",
)


def walk_stats(root, exclude_parts, exclude_suffix):
    stats = {"files": 0, "bytes": 0, "dirs": 0}
    exts = Counter()
    for dirpath, dirnames, filenames in os.walk(root):
        p = dirpath.replace(os.sep, "/")
        if any(x in p for x in exclude_parts):
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames
                       if not any(x in (p + "/" + d) for x in exclude_parts)]
        stats["dirs"] += 1
        for fn in filenames:
            if fn.lower().endswith(exclude_suffix):
                continue
            fp = os.path.join(dirpath, fn)
            try:
                st = os.lstat(fp)
            except OSError:
                continue
            if not os.path.isfile(fp):
                continue
            stats["files"] += 1
            stats["bytes"] += st.st_size
            ext = os.path.splitext(fn)[1].lower() or "(无扩展名)"
            exts[ext] += 1
    return stats, exts


def main():
    ap = argparse.ArgumentParser(description="统计授权目录并生成 scope_entry.json")
    ap.add_argument("--owner", required=True, help="你的名字")
    ap.add_argument("roots", nargs="+", help="要统计的目录（可多个）")
    ap.add_argument("--exclude", action="append", default=[],
                    help="额外排除关键词（路径包含即跳过，可多次）")
    ap.add_argument("--out", default="scope_entry.json", help="输出文件名")
    a = ap.parse_args()

    exclude_parts = BUILTIN_EXCLUDE_PARTS + [x for x in a.exclude if x]
    entry = {
        "owner": a.owner,
        "machine": {"os": platform.system(), "name": socket.gethostname()},
        "roots": [],
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    total_files = total_bytes = 0
    for root in a.roots:
        root = os.path.abspath(os.path.expanduser(root))
        if not os.path.isdir(root):
            print(f"[跳过] 目录不存在: {root}")
            continue
        stats, exts = walk_stats(root, exclude_parts, BUILTIN_EXCLUDE_SUFFIX)
        top = dict(exts.most_common(15))
        entry["roots"].append({
            "path": root,
            "excludes": a.exclude,
            "stats": {"files": stats["files"],
                      "size_gb": round(stats["bytes"] / 1024 ** 3, 2),
                      "dirs": stats["dirs"],
                      "types": top},
        })
        total_files += stats["files"]
        total_bytes += stats["bytes"]
        print(f"[{root}] 文件 {stats['files']:,} 个，{stats['bytes']/1024**3:.1f} GB")

    entry["stats_total"] = {"files": total_files,
                            "size_gb": round(total_bytes / 1024 ** 3, 2)}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(entry, f, ensure_ascii=False, indent=2)
    print(f"\n完成：{total_files:,} 个文件，{total_bytes/1024**3:.1f} GB")
    print(f"已生成 {a.out} —— 把这个文件发给 W1 负责人即可。")


if __name__ == "__main__":
    main()
