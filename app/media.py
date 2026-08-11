import os
import textwrap

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1200, 675
BG_TOP = (15, 23, 42)
BG_BOTTOM = (30, 41, 59)
ACCENT = (56, 189, 248)
TEXT_COLOR = (241, 245, 249)
MUTED = (148, 163, 184)

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


def _font(size, bold=False):
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _vertical_gradient(size, top, bottom):
    width, height = size
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(
            int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3)
        )
        draw.line([(0, y), (width, y)], fill=color)
    return image


def _wrap(draw, text, font, max_width):
    words = text.split()
    lines = []
    current = ""
    for word in words:
        probe = (current + " " + word).strip()
        if draw.textlength(probe, font=font) <= max_width:
            current = probe
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def render_card(title, brand, topic_label, out_path):
    image = _vertical_gradient((WIDTH, HEIGHT), BG_TOP, BG_BOTTOM)
    draw = ImageDraw.Draw(image)

    font_label = _font(30, bold=True)
    font_title = _font(54, bold=True)
    font_cta = _font(32, bold=True)
    font_footer = _font(30)

    draw.rectangle([40, 40, 96, 76], fill=ACCENT)
    draw.text((116, 42), topic_label.upper(), font=font_label, fill=ACCENT)

    lines = _wrap(draw, title, font_title, WIDTH - 160)
    max_title_lines = 3
    lines = lines[:max_title_lines]
    y = 180
    for line in lines:
        draw.text((80, y), line, font=font_title, fill=TEXT_COLOR)
        y += 76

    website = brand.get("website", "farrukh.top").replace("https://", "").replace("http://", "").rstrip("/")
    cta = brand.get("cta", "Follow for more insights")

    cta_y = HEIGHT - 150
    draw.line([(80, cta_y - 30), (WIDTH - 80, cta_y - 30)], fill=BG_BOTTOM)
    cta_text = f"{cta} \u2192 {website}"
    draw.text((80, cta_y), cta_text, font=font_cta, fill=ACCENT)

    footer_y = HEIGHT - 84
    draw.text((80, footer_y), brand["name"], font=font_footer, fill=TEXT_COLOR)
    draw.text(
        (WIDTH - 80 - draw.textlength(brand["x_handle"], font=font_footer), footer_y),
        brand["x_handle"],
        font=font_footer,
        fill=MUTED,
    )

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    image.save(out_path, "PNG")
    return out_path