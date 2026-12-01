#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pack_contribute.py — 组员语料贡献打包工具（W1 数据与采集）

用法：每人选 1–2 个自己愿意共享的目录，跑本脚本打包成一个 zip，
连同目录说明一起发给 W1 负责人。

    python pack_contribute.py --owner 张三 --desc "课程作业和项目代码" 目录1 [目录2...]
    python pack_contribute.py --owner 李四 --desc "论文笔记" ~/Documents/笔记 --exclude 私人 照片

行为：
  - 只打包文件，目录结构保留（zip 内为相对路径）；
  - 自动跳过：.git / node_modules / 缓存 / 编译产物 / 单个 >50MB 的大文件；
  - 跳过命中 --exclude 关键词的路径（含隐私的目录请务必排除）；
  - 生成 张三_语料.zip，内含 manifest.json（统计信息，无文件名明细可外传）。
输出：<owner>_语料.zip —— 发到群里或私发 W1 负责人即可。
"""

import argparse
import json
import os
import platform
import sys
import time
import zipfile
from collections import Counter

BUILTIN_EXCLUDE_PARTS = [
    ".git", "node_modules", "__pycache__", ".venv", "venv", "site-packages",
    ".cache", ".Trash", "Caches", ".conda", ".npm", ".cargo", ".rustup",
    ".ipynb_checkpoints", ".idea", ".vscode", "Library", "AppData",
    ".modelscope", "huggingface", "checkpoint", "weights",
]
BUILTIN_EXCLUDE_SUFFIX = (
    ".pyc", ".pyo", ".so", ".dylib", ".o", ".a", ".lock", ".tmp", ".log",
    ".class", ".DS_Store", ".bak", ".swp", ".exe", ".dll", ".iso", ".dmg",
)
MAX_FILE_MB = 50          # 单文件上限，超过跳过（不打包大文件）
MAX_TOTAL_MB = 1500       # 总包软上限，超过时提示缩减目录


def main():
    ap = argparse.ArgumentParser(description="语料贡献打包工具")
    ap.add_argument("--owner", required=True, help="你的名字")
    ap.add_argument("--desc", default="", help="一句话说明这批文件是什么")
    ap.add_argument("roots", nargs="+", help="要共享的目录（可多个）")
    ap.add_argument("--exclude", action="append", default=[], help="排除关键词，可多次")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    exclude_parts = BUILTIN_EXCLUDE_PARTS + [x for x in a.exclude if x]
    out = a.out or f"{a.owner}_语料.zip"

    manifest = {"owner": a.owner, "desc": a.desc,
                "machine": {"os": platform.system()},
                "roots": [], "stats": {"files": 0, "size_mb": 0.0},
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S")}

    total_files = total_bytes = 0
    skipped_big = skipped_excl = 0
    exts = Counter()

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for root in a.roots:
            root = os.path.abspath(os.path.expanduser(root))
            if not os.path.isdir(root):
                print(f"[跳过] 目录不存在: {root}")
                continue
            root_files = root_bytes = 0
            for dirpath, dirnames, filenames in os.walk(root):
                p = dirpath.replace(os.sep, "/")
                if any(x in p for x in exclude_parts):
                    dirnames[:] = []
                    skipped_excl += 1
                    continue
                dirnames[:] = [d for d in dirnames
                               if not any(x in (p + "/" + d) for x in exclude_parts)]
                for fn in filenames:
                    if fn.startswith(".") or fn.lower().endswith(BUILTIN_EXCLUDE_SUFFIX):
                        continue
                    full = os.path.join(dirpath, fn)
                    try:
                        st = os.lstat(full)
                    except OSError:
                        continue
                    if not os.path.isfile(full):
                        continue
                    if st.st_size > MAX_FILE_MB * 1024 * 1024:
                        skipped_big += 1
                        continue
                    arcname = os.path.relpath(full, os.path.dirname(root))
                    z.write(full, arcname)
                    root_files += 1
                    root_bytes += st.st_size
                    exts[os.path.splitext(fn)[1].lower() or "(无)"] += 1
            manifest["roots"].append({"path": root, "excludes": a.exclude,
                                      "files": root_files,
                                      "size_mb": round(root_bytes / 1024 ** 2, 1)})
            total_files += root_files
            total_bytes += root_bytes
            print(f"[{root}] 打包 {root_files:,} 文件 / {root_bytes/1024**2:.1f} MB")

    manifest["stats"] = {"files": total_files,
                         "size_mb": round(total_bytes / 1024 ** 2, 1),
                         "types": dict(exts.most_common(12))}
    with zipfile.ZipFile(out, "a") as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    print(f"\n完成：{total_files:,} 文件 / {total_bytes/1024**2:.1f} MB")
    print(f"跳过：大文件(>{MAX_FILE_MB}MB) {skipped_big} 个，排除目录 {skipped_excl} 个")
    if total_bytes / 1024 ** 2 > MAX_TOTAL_MB:
        print(f"⚠ 总包 {total_bytes/1024**2:.0f} MB 超过 {MAX_TOTAL_MB} MB，建议缩小目录后重跑")
    print(f"产出：{out} —— 发到群里或私发 W1 负责人。")


if __name__ == "__main__":
    main()
