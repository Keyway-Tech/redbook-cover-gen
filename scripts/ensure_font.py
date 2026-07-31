#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ensure_font.py — 思源黑体（Noto Sans SC）字体管理（下载 / 解析 / 持久化）

职责：
  - 首次使用时从 GitHub 下载思源黑体指定字重到 skill 的 assets/fonts/ 目录
  - 解析「字体名 → 本地 .otf 路径」映射
  - 将用户的字体偏好持久化到 config/preferences.json，便于后续复用

默认字体：NotoSansSC-Bold（粗体大字，适合封面标题）
"""

import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

# ---------------------------------------------------------------------------
# 路径约定
# ---------------------------------------------------------------------------
SKILL_DIR = Path(__file__).resolve().parent.parent          # .../redbook-cover-gen
FONT_DIR = SKILL_DIR / "assets" / "fonts"
CONFIG_DIR = SKILL_DIR / "config"
PREF_FILE = CONFIG_DIR / "preferences.json"

# ---------------------------------------------------------------------------
# 字体清单（GitHub: notofonts/noto-cjk，目录 Sans/SubsetOTF/SC）
# ---------------------------------------------------------------------------
REPO_RAW_BASE = "https://raw.githubusercontent.com/notofonts/noto-cjk/main/"
SUBDIR = "Sans/SubsetOTF/SC"

# 权重关键字 -> 文件名
FONTS = {
    "regular":   "NotoSansSC-Regular.otf",
    "bold":      "NotoSansSC-Bold.otf",
    "medium":    "NotoSansSC-Medium.otf",
    "light":     "NotoSansSC-Light.otf",
    "thin":      "NotoSansSC-Thin.otf",
    "demilight": "NotoSansSC-DemiLight.otf",
    "black":     "NotoSansSC-Black.otf",
}

DEFAULT_WEIGHT = "black"

# 核心字重（首次默认下载，控制体积）；其余字重按需懒加载
CORE_WEIGHTS = ["bold", "regular"]

_UA = {"User-Agent": "redbook-cover-gen-skill/1.0"}

# 品牌角标字体（几何粗体无衬线，如 Poppins / Futura 类）
BRAND_FONT_FILENAME = "Poppins-Bold.ttf"
BRAND_REPO_BASE = "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/"
BRAND_FALLBACK = "NotoSansSC-Bold.otf"  # 缺 Poppins 时回退


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def available_weights():
    """返回当前已下载到 assets/fonts/ 的权重列表。"""
    if not FONT_DIR.exists():
        return []
    present = []
    for w, fname in FONTS.items():
        if (FONT_DIR / fname).exists():
            present.append(w)
    return present


def resolve_weight(weight: str):
    """
    将用户给出的「字体名」解析为本地 .otf 路径。
    支持：权重关键字（bold/regular/heavy/...）、文件名、或本地绝对路径。
    返回 Path 或 None（无法解析时）。
    """
    if not weight:
        return None
    w = weight.strip()
    # 1) 直接是本地路径
    p = Path(w)
    if p.exists() and p.suffix.lower() in (".otf", ".ttf", ".ttc"):
        return p
    # 2) 权重关键字
    if w.lower() in FONTS:
        return FONT_DIR / FONTS[w.lower()]
    # 3) 文件名（可能在 assets/fonts/ 下）
    cand = FONT_DIR / w
    if cand.exists():
        return cand
    # 4) 大小写不敏感匹配文件名
    lw = w.lower()
    for f in FONT_DIR.glob("*"):
        if f.name.lower() == lw:
            return f
    return None


def _download_url(url: str, dest: Path) -> Path:
    """从任意 URL 下载字体到 dest（缺目录自动创建）。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[ensure_font] 下载 -> {url}")
    req = urllib.request.Request(url, headers=_UA)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = resp.read()
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"下载字体失败: {e}")
    dest.write_bytes(data)
    print(f"[ensure_font] 已保存 {dest} ({len(data)//1024} KB)")
    return dest


def _download(weight: str) -> Path:
    if weight not in FONTS:
        raise ValueError(f"未知字重: {weight}（可选: {', '.join(FONTS)}）")
    fname = FONTS[weight]
    # URL 编码中文目录与文件名
    rel = urllib.parse.quote(f"{SUBDIR}/{fname}")
    url = REPO_RAW_BASE + rel
    return _download_url(url, FONT_DIR / fname)


def ensure_font(weight: str = DEFAULT_WEIGHT, force: bool = False) -> Path:
    """
    确保指定字重的字体已存在，缺失则下载。返回本地 .otf 路径。
    """
    path = resolve_weight(weight)
    if path and path.exists() and not force:
        return path
    # 若 weight 是关键字但本地缺失 -> 下载
    if weight.lower() in FONTS:
        return _download(weight.lower())
    raise ValueError(f"无法解析或下载字体: {weight}")


def ensure_core(weights=None):
    """确保一组核心字重已下载（默认 CORE_WEIGHTS）。"""
    for w in (weights or CORE_WEIGHTS):
        ensure_font(w)


def ensure_brand_font() -> Path:
    """
    确保品牌角标字体（几何粗体无衬线）存在。
    优先 Poppins-Bold；缺失则尝试下载；再失败回退 NotoSansSC-Bold。
    """
    p = FONT_DIR / BRAND_FONT_FILENAME
    if p.exists():
        return p
    try:
        return _download_url(BRAND_REPO_BASE + BRAND_FONT_FILENAME, p)
    except Exception:  # noqa: BLE001
        fb = FONT_DIR / BRAND_FALLBACK
        if fb.exists():
            return fb
        return ensure_font("bold")


# ---------------------------------------------------------------------------
# 偏好持久化
# ---------------------------------------------------------------------------
def load_pref() -> dict:
    if PREF_FILE.exists():
        try:
            return json.loads(PREF_FILE.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def save_pref(pref: dict):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    PREF_FILE.write_text(json.dumps(pref, ensure_ascii=False, indent=2), encoding="utf-8")


def get_preferred_weight() -> str:
    """读取持久化偏好；无则回退默认。"""
    pref = load_pref()
    return pref.get("font_weight", DEFAULT_WEIGHT)


def set_preferred_weight(weight: str):
    pref = load_pref()
    pref["font_weight"] = weight
    save_pref(pref)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _print_menu():
    print("已下载字重:", available_weights() or "(无)")
    print("可下载字重:")
    for i, w in enumerate(FONTS, 1):
        mark = " [默认]" if w == DEFAULT_WEIGHT else ""
        print(f"  {i:2d}. {w}{mark}")


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    import argparse
    ap = argparse.ArgumentParser(description="思源黑体（Noto Sans SC）字体管理")
    ap.add_argument("--weight", default=None, help="字重关键字 (bold/regular/heavy/...)")
    ap.add_argument("--list", action="store_true", help="列出可用/已下载字重")
    ap.add_argument("--download", action="store_true", help="下载指定或全部核心字重")
    ap.add_argument("--path-of", default=None, help="输出某字重的本地路径（自动下载）")
    ap.add_argument("--set-default", default=None, help="将某字重设为持久化默认")
    args = ap.parse_args(argv)

    if args.list:
        _print_menu()
        return 0

    if args.set-default:
        set_preferred_weight(args.set-default)
        print(f"已将默认字重设为: {args.set-default}")
        return 0

    if args.path_of:
        p = ensure_font(args.path_of)
        print(p)
        return 0

    if args.download or args.weight:
        w = args.weight or DEFAULT_WEIGHT
        p = ensure_font(w)
        print(p)
        return 0

    # 无参数：交互式
    _print_menu()
    try:
        raw = input(f"选择字重（回车=默认 {DEFAULT_WEIGHT}）: ").strip()
    except EOFError:
        raw = ""
    w = raw or DEFAULT_WEIGHT
    if w.isdigit():
        idx = int(w) - 1
        keys = list(FONTS)
        if 0 <= idx < len(keys):
            w = keys[idx]
    p = ensure_font(w)
    try:
        save = input("保存为默认偏好? (y/N): ").strip().lower()
    except EOFError:
        save = "n"
    if save in ("y", "yes"):
        set_preferred_weight(w)
        print(f"已保存默认字重: {w}")
    print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
