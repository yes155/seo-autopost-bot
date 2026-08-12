import os
import textwrap

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1200, 675
BG_TOP = (15, 23, 42)
BG_BOTTOM = (30, 41, 59)
ACCENT = (56, 189, 248)
TEXT_COLOR = (241, 245, 249)
MUTED = (148, 163, 184)
PILLAR_COLORS = {
    "Technical SEO": (96, 165, 250),
    "Semantic SEO": (167, 139, 250),
    "GEO": (52, 211, 153),
    "AI SEO": (251, 113, 133),
    "AI Search": (251, 113, 133),
    "Local SEO": (250, 204, 21),
    "Brand Visibility": (56, 189, 248),
}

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
        color = tuple(int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3))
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


def _shorten(draw, text, font, max_width):
    """Fit text to one line with an ellipsis if needed."""
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + "\u2026", font=font) > max_width:
        text = text[:-1]
    return text.rstrip() + "\u2026"


def render_card(title, brand, topic_label, out_path, cta=None, handle=None):
    """Render the brand card per the Farrukh image spec.

    Layout (top to bottom, all zones filled):
      1. Top row: pillar badge (left) + farrukh.top watermark (right)
      2. Headline (<=10 words, large bold)
      3. One-line subtext (context/stakes)
      4. Divider + CTA row (link-specific or brand/follow)
      5. Footer identity row: initials + "Farrukh Abdullah \u00b7 <handle>"
    """
    image = _vertical_gradient((WIDTH, HEIGHT), BG_TOP, BG_BOTTOM)
    draw = ImageDraw.Draw(image)

    font_badge = _font(28, bold=True)
    font_title = _font(56, bold=True)
    font_sub = _font(30)
    font_cta = _font(32, bold=True)
    font_footer = _font(26)

    # ---- Zone 1: pillar badge (left) + watermark (right) ----
    topic_key = (topic_label or "").strip()
    pillar = topic_key
    badge_color = PILLAR_COLORS.get(pillar, ACCENT)
    badge_text = pillar.upper()
    badge_w = draw.textlength(badge_text, font=font_badge) + 36
    bx = 40
    draw.rounded_rectangle([bx, 40, bx + badge_w, 84], radius=12, fill=badge_color)
    draw.text((bx + 18, 52), badge_text, font=font_badge, fill=(15, 23, 42))

    website = brand.get("website", "https://farrukh.top").replace("https://", "").replace("http://", "").rstrip("/")
    watermark = website.lower()
    ww = draw.textlength(watermark, font=font_badge)
    draw.text((WIDTH - 40 - ww, 52), watermark, font=font_badge, fill=MUTED)

    # ---- Zone 2: headline (<=10 words, large bold) ----
    words = title.split()
    if len(words) > 10:
        title = " ".join(words[:10]).rstrip(",-;:") + "\u2026"
    lines = _wrap(draw, title, font_title, WIDTH - 160)
    lines = lines[:2]
    y = 150
    for line in lines:
        draw.text((80, y), line, font=font_title, fill=TEXT_COLOR)
        y += 78

    # ---- Zone 3: one-line subtext ----
    subtext = _subtext(brand, topic_label)
    draw.text((80, y + 4), subtext, font=font_sub, fill=MUTED)
    y += 66

    # ---- Zone 4: divider + CTA row ----
    cta_line_y = HEIGHT - 160
    draw.line([(80, cta_line_y - 34), (WIDTH - 80, cta_line_y - 34)], fill=(58, 72, 94))
    cta_text = cta or _default_cta(brand)
    draw.text((80, cta_line_y), cta_text, font=font_cta, fill=ACCENT)

    # ---- Zone 5: footer identity row ----
    footer_y = HEIGHT - 88
    initials = "FA"
    draw.rounded_rectangle([80, footer_y - 8, 80 + 44, footer_y + 36], radius=22, fill=ACCENT)
    draw.text((80 + 13, footer_y + 2), initials, font=font_badge, fill=(15, 23, 42))
    name_x = 80 + 60
    draw.text((name_x, footer_y + 2), brand["name"], font=font_footer, fill=TEXT_COLOR)
    if handle:
        hw = draw.textlength(handle, font=font_footer)
        draw.text((WIDTH - 80 - hw, footer_y + 2), handle, font=font_footer, fill=MUTED)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    image.save(out_path, "PNG")
    return out_path


def _subtext(brand, topic_label):
    tagline = brand.get("tagline", "").strip()
    if topic_label:
        return f"{topic_label} \u2014 {tagline}"
    return tagline or "Breaking down what actually moves rankings today"


def _default_cta(brand):
    return f"More like this \u2192 {brand.get('website', 'https://farrukh.top').replace('https://', '').replace('http://', '').rstrip('/')}"
