"""Draws the year card as a 1080x1350 PNG with Pillow (no system libraries needed)."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

from chesslens.card import CardStats, TIME_CLASSES

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "card"
W, H = 1080, 1350
SQ = 135
APP_URL = "chesslensanalysis.streamlit.app"

PALETTES = {
    "Knight": dict(dark="#E4573D", light="#FBEBDD", ink="#1E1410", muted="#8A5A48", accent="#B8392A",
                   link="#F2917C", cal=["#3A2C26", "#7A2E22", "#B4412E", "#E4573D", "#FF9A7E"]),
    "Bishop": dict(dark="#14857A", light="#E3F4F1", ink="#0B2421", muted="#466E69", accent="#0F6E65",
                   link="#7FD3C8", cal=["#1E3734", "#0E4A44", "#14857A", "#2FB3A5", "#8FE3D8"]),
    "Rook": dict(dark="#D49A1E", light="#FBF1DA", ink="#231A07", muted="#7A6431", accent="#8F6410",
                 link="#F2C866", cal=["#3A3020", "#6E4F10", "#A87A18", "#D49A1E", "#F7CD6A"]),
    "King": dict(dark="#2F5AA8", light="#E8EFFB", ink="#0E1A33", muted="#4F6385", accent="#2F5AA8",
                 link="#9DB8EC", cal=["#22304D", "#1F3A6E", "#2F5AA8", "#4F84D8", "#9DC0F5"]),
    "Queen": dict(dark="#9B3576", light="#F9E7F1", ink="#22101B", muted="#7D4C67", accent="#8A2C68",
                  link="#E59AC6", cal=["#3A2532", "#5A1F45", "#9B3576", "#C9549B", "#F0A3D0"]),
}


@lru_cache(maxsize=64)
def font(weight: int, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(ASSETS / f"bricolage-{weight}.ttf"), size)


def fitted(draw, text, weight, size, width, minimum=18):
    """Largest font size up to `size` at which `text` fits in `width` pixels."""
    while size > minimum and draw.textlength(text, font=font(weight, size)) > width:
        size -= 2
    return font(weight, size)


def blend(a: str, b: str, t: float) -> str:
    """Colour `t` of the way from hex colour a to b."""
    pa, pb = (tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) for h in (a, b))
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(pa, pb))


def piece_layer(piece: str, ink: str, size=420) -> Image.Image:
    mask = Image.open(ASSETS / f"{piece.lower()}.png").convert("RGBA").getchannel("A").resize((size, size), Image.LANCZOS)
    layer = Image.new("RGBA", (size, size), ink)
    layer.putalpha(mask)
    return layer


def render(s: CardStats, username: str) -> bytes:
    c = PALETTES[s.piece]
    img = Image.new("RGB", (W, H), c["ink"])
    d = ImageDraw.Draw(img)

    # checkerboard
    for row in range(8):
        for col in range(8):
            d.rectangle([col * SQ, row * SQ, col * SQ + SQ - 1, row * SQ + SQ - 1],
                        fill=c["dark"] if (row + col) % 2 else c["light"])

    # title block
    d.rectangle([0, 0, 674, 404], fill=c["light"])
    d.text((48, 44), "@" + username, font=fitted(d, "@" + username, 700, 30, 580), fill=c["ink"], anchor="lt")
    d.text((48, 84), s.period.label, font=font(500, 26), fill=c["muted"], anchor="lt")
    d.text((44, 404 - 44), s.piece, font=font(800, 168), fill=c["dark"], anchor="ls")
    nick = f"The {s.nickname}"
    d.text((48, 404 - 44 - 150), nick, font=fitted(d, nick, 700, 64, 580, 36), fill=c["ink"], anchor="ls")

    # piece with a hard shadow
    piece = piece_layer(s.piece, c["ink"])
    shadow = Image.new("RGBA", piece.size, (0, 0, 0, 0))
    shadow.putalpha(ImageChops.multiply(piece.getchannel("A"), Image.new("L", piece.size, 56)))
    img.paste(shadow, (650 + 10, -6 + 14), shadow)
    img.paste(piece, (650, -6), piece)

    # three numbers
    streak_label = "day in a row" if s.longest_streak == 1 else "days in a row"
    numbers = [
        (0, 405, c["ink"], c["light"], f"{s.games:,}", "games played"),
        (405, 270, c["dark"], c["ink"], f"{s.days_played:,}", f"of {s.days_possible:,} days played"),
        (675, 405, c["light"], c["ink"], f"{s.longest_streak:,}", streak_label),
    ]
    for x, w, bg, fg, value, label in numbers:
        d.rectangle([x, 540, x + w - 1, 809], fill=bg)
        d.text((x + 36, 809 - 34), label, font=fitted(d, label, 600, 30, w - 72, 22), fill=fg, anchor="ld")
        d.text((x + 33, 809 - 34 - 44), value, font=fitted(d, value, 800, 128, w - 72, 56), fill=fg, anchor="ls")

    # three tiles
    d.rectangle([0, 810, W - 1, 944], fill=c["light"])
    for x in (405, 675):
        d.rectangle([x - 3, 810, x - 1, 944], fill=c["ink"])
    peak = f"{s.peak_rating:,}" if s.peak_rating else "Unrated"
    tiles = [
        (0, 405, "Most played", f"{s.main_class.title()}, {s.main_share * 100:.0f}% of games", None),
        (405, 270, "Peak rating", peak, s.main_class),
        (675, 405, "Favourite opening", s.opening, f"played {s.opening_games:,} times"),
    ]
    for x, w, label, big, small in tiles:
        d.text((x + 36, 830), label, font=font(600, 22), fill=c["muted"], anchor="lt")
        d.text((x + 36, 860), big, font=fitted(d, big, 800, 34, w - 72, 20), fill=c["ink"], anchor="lt")
        if small:
            d.text((x + 36, 904), small, font=fitted(d, small, 700, 22, w - 72, 16), fill=c["accent"], anchor="lt")
    # time-control split bar
    bx, by, bw, bh = 36, 906, 405 - 72, 18
    d.rectangle([bx, by, bx + bw, by + bh], fill=c["ink"])
    shades = {"bullet": c["cal"][4], "blitz": c["cal"][3], "rapid": c["cal"][2], "daily": c["muted"]}
    order = [s.main_class] + [tc for tc in TIME_CLASSES if tc != s.main_class]
    cursor = bx + 2
    inner = bw - 3
    for tc in order:
        seg = round(s.class_shares.get(tc, 0) * inner)
        if seg > 0:
            d.rectangle([cursor, by + 2, min(cursor + seg - 1, bx + bw - 2), by + bh - 2],
                        fill=c["dark"] if tc == s.main_class else shades[tc])
            cursor += seg

    # calendar
    d.rectangle([0, 945, W - 1, 1079], fill=c["ink"])
    gx, gy, cell_h, gap = 40, 963, 12, 2
    cell_w = (W - 2 * gx - 52 * gap) / 53
    faint = blend(c["ink"], c["cal"][0], 0.45)
    for i, level in enumerate(s.calendar):
        if level is None:
            continue
        col, row = divmod(i, 7)
        x0 = gx + col * (cell_w + gap)
        y0 = gy + row * (cell_h + gap)
        fill = faint if level == -1 else c["cal"][level]
        d.rectangle([round(x0), y0, round(x0 + cell_w) - 1, y0 + cell_h - 1], fill=fill)

    # footer
    d.text((48, H - 40 - 28 - 14), "What's your piece?", font=font(800, 64), fill=c["light"], anchor="ls")
    d.text((48, H - 40), APP_URL, font=font(600, 28), fill=c["link"], anchor="ls")
    d.text((W - 48, H - 40), "ChessLens", font=font(800, 30), fill=c["light"], anchor="rs")

    out = BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()
