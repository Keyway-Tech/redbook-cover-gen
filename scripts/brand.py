#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""brand.py — 品牌角标（用户首次运行时初始化，可留空，本地记忆）。

品牌名由用户初始化，写入 config/brand.json；未设置（enabled=false）时渲染不画品牌。
渲染时把品牌名拆成两行（上/下），两行彼此左对齐。
"""
import json
from pathlib import Path

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
BRAND_CONFIG_PATH = CONFIG_DIR / "brand.json"


def load_brand():
    """返回 (top, bottom) 元组；未设置/关闭时返回 None。"""
    if not BRAND_CONFIG_PATH.exists():
        return None
    try:
        data = json.loads(BRAND_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not data.get("enabled", False):
        return None
    top = data.get("top", "") or ""
    bottom = data.get("bottom", "") or ""
    if not top and not bottom:
        return None
    return (top, bottom)


def save_brand(top, bottom):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    BRAND_CONFIG_PATH.write_text(
        json.dumps({"enabled": True, "top": top, "bottom": bottom},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def save_unset():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    BRAND_CONFIG_PATH.write_text(
        json.dumps({"enabled": False}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def split_two_lines(name):
    """把品牌名拆成 (上, 下) 两行：
      - 含空格：按最后一个空格拆（前半上、后半下）；
      - 单一驼峰词（XiaoTao）：在最后一个大写字母处拆；
      - 其它：从中间拆。
    """
    name = (name or "").strip()
    if not name:
        return ("", "")
    if " " in name:
        i = name.rstrip().rfind(" ")
        return (name[:i].strip(), name[i + 1:].strip())
    ups = [i for i, c in enumerate(name) if c.isupper() and i > 0]
    if ups:
        k = ups[-1]
        return (name[:k], name[k:])
    mid = len(name) // 2
    return (name[:mid], name[mid:])


def init_brand_interactive():
    """首次运行交互初始化；返回 (top, bottom) 或 None，并持久化。"""
    print("[brand] 初始化底部品牌角标（直接回车 = 不使用品牌）：")
    try:
        raw = input("品牌名（如 XiaoTao）: ").strip()
    except EOFError:
        raw = ""
    if not raw:
        save_unset()
        return None
    top, bottom = split_two_lines(raw)
    save_brand(top, bottom)
    return (top, bottom)


def resolve_brand(interactive=False):
    """解析品牌：
      - brand.json 已存在：尊重其配置（启用则返回 (top,bottom)，禁用则返回 None，不再追问）；
      - brand.json 不存在（真正首次）：按 interactive 决定是否询问初始化。
    """
    if BRAND_CONFIG_PATH.exists():
        return load_brand()
    if interactive:
        return init_brand_interactive()
    return None
