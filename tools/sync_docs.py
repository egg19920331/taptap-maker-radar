#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把生成器产出的 site/ 同步到 GitHub Pages 发布目录 docs/。

GitHub Pages 的「Deploy from a branch」只支持仓库根目录或 /docs，
而 run.py 固定输出到 site/，所以这里维护一份发布副本：

    python3 run.py build
    python3 tools/sync_docs.py

脚本会删除 docs/ 中已经过期的日报/周报页面（避免 --reset 后旧页面复活），
并保留 .nojekyll 与自定义域名文件 CNAME。
"""

from __future__ import annotations

import filecmp
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "site"
DST = ROOT / "docs"
KEEP = {".nojekyll", "CNAME"}


def main() -> int:
    if not (SRC / "index.html").is_file():
        print("✗ 缺少 site/index.html，请先运行 python3 run.py build", file=sys.stderr)
        return 1

    DST.mkdir(parents=True, exist_ok=True)
    src_files = {p.relative_to(SRC) for p in SRC.rglob("*") if p.is_file()}
    dst_files = {p.relative_to(DST) for p in DST.rglob("*") if p.is_file()}

    removed = 0
    for rel in sorted(dst_files - src_files):
        if rel.name in KEEP:
            continue
        (DST / rel).unlink()
        removed += 1
        parent = (DST / rel).parent
        while parent != DST:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent

    changed = 0
    for rel in sorted(src_files):
        s, d = SRC / rel, DST / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        if not d.is_file() or not filecmp.cmp(s, d, shallow=False):
            shutil.copy2(s, d)
            changed += 1

    nojekyll = DST / ".nojekyll"
    if not nojekyll.is_file():
        nojekyll.write_text("", encoding="utf-8")
        changed += 1

    print(f"✓ docs/ 已同步：{len(src_files)} 个文件，新增/更新 {changed} 个，"
          f"清理过期 {removed} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
