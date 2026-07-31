#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
output_dir.py — 封面输出目录管理与偏好持久化

职责：
  - 解析封面输出根目录（持久化偏好 → 默认）
  - 首次使用（无偏好）询问/回退并持久化：TTY 交互询问，非 TTY 静默采用默认目录并同样持久化（生成本地记忆）
  - 在根目录下创建 <title>_<YYYYMMDD>/ 子目录（默认根目录 = skill 内部的 output/ 目录）
  - 同一标题+日期复用同一子目录（用于覆盖更新，不另建目录）
  - CLI: --show / --set <path> / --reset / --resolve <title>
"""

import json
import os
import re
import sys
from datetime import date
from pathlib import Path

# ---------------------------------------------------------------------------
# 路径约定
# ---------------------------------------------------------------------------
SKILL_DIR = Path(__file__).resolve().parent.parent          # .../redbook-cover-gen
CONFIG_DIR = SKILL_DIR / "config"
PREF_FILE = CONFIG_DIR / "output_dir.json"
DEFAULT_ROOT = SKILL_DIR / "output"  # 默认落到 skill 内部的 output/ 目录
SUBFOLDER = ""                                               # 不再额外嵌套 covers-output，直接 <root>/<title>_<date>/


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------
def _safe_segment(s: str) -> str:
    """目录/文件名安全化：去除路径分隔符、控制字符、Windows 非法字符；截断 60。"""
    if not s:
        return "untitled"
    s = s.strip()
    s = re.sub(r'[\\/:*?"<>|\n\r\t]', '_', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return (s[:60].rstrip() or "untitled")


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
    PREF_FILE.write_text(
        json.dumps(pref, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def get_output_root() -> Path:
    """获取封面输出根目录：持久化偏好 → 默认 skill 目录。"""
    pref = load_pref()
    root = pref.get("output_root")
    if root:
        p = Path(root)
        if p.exists():
            return p
    return DEFAULT_ROOT


def set_output_root(root: Path):
    pref = load_pref()
    pref["output_root"] = str(Path(root).resolve())
    save_pref(pref)


# ---------------------------------------------------------------------------
# 首次使用交互询问
# ---------------------------------------------------------------------------
def interactive_prompt_root() -> Path:
    """首次使用、TTY 环境下交互询问用户选择落盘根目录；非 TTY 回退默认。"""
    if not sys.stdin.isatty():
        return DEFAULT_ROOT
    print(f"[output_dir] 首次使用，请选择封面落盘根目录。")
    print(f"  默认（skill 内部的 output/ 目录）: {DEFAULT_ROOT}")
    print(f"  输入绝对路径自定义，或直接回车接受默认。")
    try:
        raw = input("路径 (回车=默认): ").strip()
    except EOFError:
        raw = ""
    chosen = Path(raw) if raw else DEFAULT_ROOT
    chosen.mkdir(parents=True, exist_ok=True)
    set_output_root(chosen)
    print(f"[output_dir] 已保存输出根目录: {chosen}")
    return chosen


# ---------------------------------------------------------------------------
# 解析本次任务的输出目录
# ---------------------------------------------------------------------------
def resolve_output_dir(title: str, prefer_date: date | None = None) -> Path:
    """
    返回本次任务的输出目录：<root>/<SUBFOLDER>/<safe_title>_<YYYYMMDD>/
    若子目录已存在则复用（用于修改/重新生成，不另建目录）。
    首次使用（无持久化偏好）时生成本地记忆：
      - 交互终端(TTY)：询问用户落盘目录偏好并持久化；
      - 非交互：以默认目录(skill 内部的 output/ 目录)持久化，不再追问。
    """
    pref = load_pref()
    root_str = pref.get("output_root")
    if not root_str:
        if sys.stdin.isatty():
            root = interactive_prompt_root()          # 询问 + 持久化
        else:
            root = DEFAULT_ROOT
            set_output_root(root)                     # 非交互也生成记忆（默认 skill 内部的 output/ 目录）
    else:
        root = Path(root_str)

    d = prefer_date or date.today()
    seg_date = d.strftime("%Y%m%d")
    safe = _safe_segment(title)
    out_dir = root
    if SUBFOLDER:
        out_dir = out_dir / SUBFOLDER
    out_dir = out_dir / f"{safe}_{seg_date}"
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def build_output_path(title: str, suffix: str = "cover", ext: str = "png") -> Path:
    """返回完整输出文件路径（自动创建中间目录；同标题+日期复用同一目录）。"""
    d = resolve_output_dir(title)
    safe = _safe_segment(title)
    return d / f"{safe}_{suffix}.{ext}"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    import argparse
    ap = argparse.ArgumentParser(description="封面输出目录管理")
    ap.add_argument("--show", action="store_true", help="显示当前输出根目录与解析示例")
    ap.add_argument("--set", dest="set_path", default=None, help="设置输出根目录")
    ap.add_argument("--reset", action="store_true", help="重置为默认 (skill 内部的 output/ 目录)")
    ap.add_argument("--resolve", default=None, help="解析并打印某标题的输出文件路径")
    args = ap.parse_args(argv)

    if args.reset:
        if PREF_FILE.exists():
            PREF_FILE.unlink()
        print(f"已重置输出根目录为默认: {DEFAULT_ROOT}")
        return 0

    if args.set_path:
        p = Path(args.set_path).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        set_output_root(p)
        print(f"已设置输出根目录: {p}")
        return 0

    if args.resolve:
        print(build_output_path(args.resolve))
        return 0

    # 默认：--show
    root = get_output_root()
    pref = load_pref()
    layout = root if not SUBFOLDER else root / SUBFOLDER
    print(f"当前输出根目录: {root}")
    print(f"来源: {'持久化偏好' if 'output_root' in pref else '默认 (skill 内部的 output/ 目录)'}")
    print(f"子目录布局: {layout} / <title>_<YYYYMMDD>/")
    print(f"示例: {build_output_path('AI如何帮助企业降本增效')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
