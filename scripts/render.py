#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
render.py — 在底图上叠加杂志感艺术大标题封面（1080×1800，3:5）

图层（底→顶）：
  1. 底图（用户变量，cover-fit 铺满画布、居中裁切）
  2. 全图基底黑色蒙层（透明度 85%，即仅 15% 不透明，与画布同尺寸，轻压暗以保证白字可读）
  3. 标题安全蒙层（仅罩标题文字包围盒，黑色羽化渐变，自适应不透明度 0–25%）
  4. 标题文字层（极粗黑体纯白、无描边无阴影、底锚定、左对齐）
  5. 品牌角标（用户首次运行时提供，可留空；两行左对齐彼此对齐，示例 Xiao/Tao）

设计常量与定位公式见 SKILL.md / references/style-guide.md。
字体：标题思源黑体 Black（font-weight≥900）；品牌 Poppins Bold（几何粗体无衬线）。
依赖: Pillow。
"""

import sys
from math import ceil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ensure_font import (  # noqa: E402
    ensure_font,
    ensure_brand_font,
    resolve_weight,
    get_preferred_weight,
    set_preferred_weight,
    FONTS,
    DEFAULT_WEIGHT,
)
from output_dir import build_output_path, load_pref as load_output_pref, interactive_prompt_root  # noqa: E402
from brand import resolve_brand, BRAND_CONFIG_PATH, init_brand_interactive  # noqa: E402

# ---------------------------------------------------------------------------
# 画布
# ---------------------------------------------------------------------------
W, H = 1080, 1800                              # 3:5 小红书封面标准

# ---------------------------------------------------------------------------
# 标题定位常量（核心）
# ---------------------------------------------------------------------------
TITLE_LEFT = 102                               # 左边距（≈9.4% 画布宽）
TITLE_ANCHOR_BOTTOM = 1140                     # 最后一段行框底边固定 y（底锚定）
TITLE_FONT_SIZE = 150                          # 期望字号（汉字方块字宽 ≈150–153px）
TITLE_LINE_HEIGHT = 180                         # = 1.2 × 字号（行首间距实测 177–180px）
TITLE_MAX_LINE_PX = 880                         # 每行最大像素宽（左102 + ≤5字，右侧留 ≥98px）
TITLE_MAX_CHARS = 5                            # 贪婪换行每行最多字数
TITLE_COLOR = (255, 255, 255)                  # 纯白实心，无描边/阴影/渐变
TOP_SAFE_LINE = 300                            # 文字块顶部不得越过的安全线
SHRINK_LADDER = [150, 130, 110, 90]            # 兜底缩字阶梯（行高同比例 = size×1.2）
TITLE_MAX_LINES = 4                            # 建议行数上限

# ---------------------------------------------------------------------------
# 全图基底黑色蒙层（介于底图与文字之间，统一压暗以保证白字可读）
# ---------------------------------------------------------------------------
BASE_OVERLAY_COLOR = (0, 0, 0)
BASE_OVERLAY_ALPHA = int(round(255 * 0.15))    # 透明度 85% → 仅 15% 不透明的轻压暗黑蒙版（与画布同尺寸）

# ---------------------------------------------------------------------------
# 安全蒙层（仅罩标题包围盒）
# ---------------------------------------------------------------------------
MASK_MAX_ALPHA = 64                            # 25% of 255
MASK_FEATHER = 100                             # 边缘羽化半径(px)

# ---------------------------------------------------------------------------
# 品牌角标（文字内容由 config/brand.json 初始化，见 brand.py；以下为排版常量）
# ---------------------------------------------------------------------------
BRAND_SIZE = 48                                # ≈44–53px
BRAND_PITCH = 50                               # 两行几乎无额外行距（≈0–5px）
BRAND_BOTTOM_Y = 1558                          # 底边固定 y（= H - 242，画布高 86.6% 处）
BRAND_COLOR = (255, 255, 255)

# 触发语义换行的标点（中英文）
_BREAK_PUNCT = set("。！？，、；：…—·!.?,;:")

# 不得作行首的字符：标点 + 常见虚词（避免孤字/虚词换行）
_BAD_START = set(
    "。！？，、；：…—·!.?,;:的了个人们地得到着过与及或把被让使在是都也很更最其此所为"
)


# ---------------------------------------------------------------------------
# 字体解析
# ---------------------------------------------------------------------------
def pick_font(user_font_path, user_font_name, interactive=False):
    """优先级：--font-path > --font-name > 持久化偏好 > 默认 Black。"""
    if user_font_path:
        p = resolve_weight(user_font_path)
        if p and p.exists():
            return p
        raise FileNotFoundError(f"字体路径不存在: {user_font_path}")
    if user_font_name:
        return ensure_font(user_font_name)
    if interactive:
        from ensure_font import available_weights
        print("已下载字重:", available_weights() or "(无)")
        try:
            raw = input("选择字重（回车=默认 black）: ").strip()
        except EOFError:
            raw = ""
        w = raw or DEFAULT_WEIGHT
        return ensure_font(w)
    pref = get_preferred_weight()
    try:
        return ensure_font(pref)
    except Exception:  # noqa: BLE001
        return ensure_font(DEFAULT_WEIGHT)


# ---------------------------------------------------------------------------
# 文本工具
# ---------------------------------------------------------------------------
def wrap_title(text, font, max_chars, max_px):
    """
    标题换行：
      - 显式 \\n 强制换行；
      - 语义换行：遇到标点即断行，标点（含连续标点）留在段尾；
      - 标点前文本若仍超长，按 ≤max_chars 字且 ≤max_px 像素贪婪折行；
      - 避免行首标点/虚词（从上一行借 1 字）；
      - 避免末行孤字（仅 1 字且前一段 >1 字，则从上一行借 1 字）。
    """
    raw_lines = []

    for para in text.split("\n"):
        if not para:
            raw_lines.append("")
            continue

        cur = ""
        i = 0
        while i < len(para):
            ch = para[i]

            if ch in _BREAK_PUNCT:
                # 吞掉连续标点，作为一个整体终止符
                punct = ch
                j = i + 1
                while j < len(para) and para[j] in _BREAK_PUNCT:
                    punct += para[j]
                    j += 1
                i = j

                # 标点优先贴在前文末尾；若贴上去超宽，则标点前先断行，标点独占一段
                if cur and font.getlength(cur + punct) <= max_px:
                    cur += punct
                    raw_lines.append(cur)
                    cur = ""
                else:
                    if cur:
                        raw_lines.append(cur)
                    raw_lines.append(punct)
                    cur = ""
                continue

            test = cur + ch
            if cur and (len(test) > max_chars or font.getlength(test) > max_px):
                raw_lines.append(cur)
                cur = ch
            else:
                cur = test
            i += 1

        if cur:
            raw_lines.append(cur)

    lines = [ln for ln in raw_lines if ln != ""]
    if not lines:
        lines = [""]

    # 避免行首标点/虚词
    for i in range(1, len(lines)):
        while lines[i] and lines[i][0] in _BAD_START and len(lines[i - 1]) > 1:
            lines[i] = lines[i - 1][-1] + lines[i]
            lines[i - 1] = lines[i - 1][:-1]

    # 避免末行孤字
    if len(lines) >= 2 and len(lines[-1]) == 1 and len(lines[-2]) > 1:
        moved = lines[-2][-1]
        lines[-2] = lines[-2][:-1]
        lines[-1] = moved + lines[-1]

    return lines


def layout_title(title, font_path, max_lines=TITLE_MAX_LINES):
    """
    按底锚定公式计算标题布局，超行数则等比缩字。
    返回 (size, line_h, lines, box_top, box_bottom)。
    box_bottom 恒为 TITLE_ANCHOR_BOTTOM（最后一段行框底边）。
    """
    for size in SHRINK_LADDER:
        line_h = int(round(size * 1.2))
        font = ImageFont.truetype(font_path, size)
        lines = wrap_title(title, font, TITLE_MAX_CHARS, TITLE_MAX_LINE_PX)
        n = len(lines)
        box_top = TITLE_ANCHOR_BOTTOM - n * line_h
        if n <= max_lines and box_top >= TOP_SAFE_LINE:
            return size, line_h, lines, box_top, TITLE_ANCHOR_BOTTOM
    raise ValueError("标题过长，请精简在 16 字以内")


# ---------------------------------------------------------------------------
# 底图 / 蒙层 / 绘制
# ---------------------------------------------------------------------------
def load_base_image(path, w, h):
    """cover-fit：等比缩放填充至 w×h 并居中裁剪，不留边。"""
    img = Image.open(path).convert("RGBA")
    iw, ih = img.size
    scale = max(w / iw, h / ih)
    nw, nh = int(iw * scale), int(ih * scale)
    img = img.resize((nw, nh), Image.LANCZOS)
    left = (nw - w) // 2
    top = (nh - h) // 2
    return img.crop((left, top, left + w, top + h))


def add_base_overlay(img, alpha):
    """全图画布尺寸黑色蒙层（介于底图与文字之间），不透明度 alpha(0–255)。"""
    overlay = Image.new("RGBA", img.size, BASE_OVERLAY_COLOR + (alpha,))
    return Image.alpha_composite(img, overlay)


def safe_mask_alpha(base, box):
    """测量标题包围盒区域平均亮度，亮则加强蒙层、暗则不加强（0–25%）。"""
    x0 = max(0, box[0] - MASK_FEATHER)
    y0 = max(0, box[1] - MASK_FEATHER)
    x1 = min(W, box[2] + MASK_FEATHER)
    y1 = min(H, box[3] + MASK_FEATHER)
    region = base.crop((x0, y0, x1, y1)).convert("L")
    px = list(region.resize((24, 24)).tobytes())
    lum = sum(px) / len(px) if px else 255
    t = (lum - 70) / (220 - 70)               # ≤70 够暗→0；≥220 亮→满
    t = max(0.0, min(1.0, t))
    return int(round(MASK_MAX_ALPHA * t))


def add_safe_mask(img, box, alpha):
    """在标题包围盒上叠加黑色羽化渐变（从盒心向外羽化，不覆盖全图）。"""
    mask = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(mask)
    d.rectangle([box[0], box[1], box[2], box[3]], fill=(0, 0, 0, alpha))
    mask = mask.filter(ImageFilter.GaussianBlur(radius=MASK_FEATHER / 2))
    return Image.alpha_composite(img, mask)


def draw_title(draw, lines, size, line_h, box_top, font_path):
    """左对齐绘制标题，每行左上角按 180px 行高向下排列。"""
    font = ImageFont.truetype(font_path, size)
    y = box_top
    for ln in lines:
        draw.text((TITLE_LEFT, y), ln, font=font, fill=TITLE_COLOR, anchor="lt")
        y += line_h


def draw_brand(draw, brand_font_path, top, bottom):
    """用户品牌角标：两行（top 上 / bottom 下）左对齐彼此对齐，整块水平居中，底边固定 1558。"""
    font = ImageFont.truetype(brand_font_path, BRAND_SIZE)
    w1 = font.getlength(top)
    w2 = font.getlength(bottom)
    bw = max(w1, w2)
    x_left = W / 2 - bw / 2                      # 块中心 x = 540
    y_top = BRAND_BOTTOM_Y - 2 * BRAND_PITCH      # 块底边固定 1558
    draw.text((x_left, y_top), top, font=font, fill=BRAND_COLOR, anchor="lt")
    draw.text((x_left, y_top + BRAND_PITCH), bottom,
              font=font, fill=BRAND_COLOR, anchor="lt")


# ---------------------------------------------------------------------------
# 首次运行交互初始化
# ---------------------------------------------------------------------------
def choose_brand_font(brand_lines):
    """品牌角标字体选择：纯拉丁字符用 Poppins（几何粗体）；含中文等非拉丁字符回退思源黑体 Black（CJK 可渲染）。"""
    text = "".join(brand_lines)
    if all(ord(c) < 128 for c in text):
        return ensure_brand_font()
    return ensure_font("black")


def ensure_first_run_setup():
    """TTY 环境下，首次运行时依次询问落盘目录与品牌名并持久化。"""
    if not sys.stdin.isatty():
        return
    if "output_root" not in load_output_pref():
        interactive_prompt_root()
    if not BRAND_CONFIG_PATH.exists():
        init_brand_interactive()


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def render(image, title, font_path=None, font_name=None, output=None,
           width=W, height=H, mask=True, brand=True, base_overlay=True):
    fp = pick_font(font_path, font_name, interactive=False)
    base = load_base_image(image, width, height)
    img = base

    # 全图基底黑色蒙层（介于底图与文字之间，轻压暗，透明度 85% 即 15% 不透明）
    if base_overlay:
        img = add_base_overlay(img, BASE_OVERLAY_ALPHA)

    # 标题布局
    size, line_h, lines, box_top, box_bottom = layout_title(title, str(fp))
    font = ImageFont.truetype(str(fp), size)
    max_w = max((font.getlength(ln) for ln in lines), default=0)
    box = (TITLE_LEFT, box_top, TITLE_LEFT + int(ceil(max_w)), box_bottom)

    # 安全蒙层（仅罩标题包围盒，自适应不透明度；基底蒙层已压暗时此处自然趋近 0）
    if mask:
        alpha = safe_mask_alpha(img, box)
        if alpha > 0:
            img = add_safe_mask(img, box, alpha)

    draw = ImageDraw.Draw(img)
    draw_title(draw, lines, size, line_h, box_top, str(fp))

    if brand:
        brand_lines = resolve_brand(interactive=sys.stdin.isatty())
        if brand_lines:
            bf = choose_brand_font(brand_lines)
            draw_brand(draw, str(bf), brand_lines[0], brand_lines[1])

    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    ext = out.suffix.lower()
    if ext in (".jpg", ".jpeg"):
        img.convert("RGB").save(out, "JPEG", quality=95)
    else:
        img.convert("RGB").save(out, "PNG")
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="在底图上叠加杂志感艺术大标题封面（1080×1800）")
    ap.add_argument("--image", required=True, help="底图路径")
    ap.add_argument("--title", required=True, help="主标题（可用 \\n 手动换行）")
    ap.add_argument("--font-path", default=None, help="显式本地字体 .ttf/.otf 路径")
    ap.add_argument("--font-name", default=None, help="字重关键字或 assets/fonts/ 下文件名")
    ap.add_argument("--output", default=None, help="输出 PNG/JPG 路径")
    ap.add_argument("--width", type=int, default=W)
    ap.add_argument("--height", type=int, default=H)
    ap.add_argument("--no-mask", action="store_true", help="关闭标题安全蒙层")
    ap.add_argument("--no-base-overlay", action="store_true", help="关闭全图 85% 黑色基底蒙层（仅 15% 不透明）")
    ap.add_argument("--no-brand", action="store_true", help="不绘制用户品牌角标")
    args = ap.parse_args(argv if argv is not None else sys.argv[1:])

    ensure_first_run_setup()

    if not args.output:
        args.output = str(build_output_path(args.title))

    out = render(
        image=args.image,
        title=args.title,
        font_path=args.font_path,
        font_name=args.font_name,
        output=args.output,
        width=args.width,
        height=args.height,
        mask=not args.no_mask,
        base_overlay=not args.no_base_overlay,
        brand=not args.no_brand,
    )
    print(f"[render] 已生成封面: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
