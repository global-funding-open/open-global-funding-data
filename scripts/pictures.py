"""The picture that travels with a shared listing: its title, amount and deadline in the site's own colours.

The font is Inter, under the SIL Open Font License (scripts/fonts/LICENSE.txt).
"""
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parent / "fonts"
WIDTH, HEIGHT, EDGE = 1200, 630, 72  # The size that Facebook, WhatsApp, LinkedIn and X ask for.
TEAL, INK, MUTE, SOFT, WHITE, AMBER = "#2b6777", "#13292f", "#4a636b", "#e6f0f2", "#ffffff", "#8a4b00"
NOTE = "Good to know"
SQUARES = (((6, 192), "#2b6777"), ((72, 140.5), "#2f9ba3"), ((138, 89.5), "#4fd1c5"), ((204.5, 38), "#f5a623"))  # As in docs/logo.svg.


@lru_cache(maxsize=None)
def font(size, bold=False):
    return ImageFont.truetype(str(FONTS / f"Inter-{'Bold' if bold else 'Regular'}.ttf"), size)


@lru_cache(maxsize=None)
def logo(size):
    big = Image.new("RGB", (1024, 1024), WHITE)  # Drawn large and made smaller, so that the edges are smooth.
    draw = ImageDraw.Draw(big)
    draw.line([(126, 870), (922, 256)], fill="#95e3dc", width=60)
    for (x, y), colour in SQUARES:
        draw.rounded_rectangle([x * 4, y * 4, (x + 51.5) * 4, (y + 51.5) * 4], 60, fill=colour)
    return big.resize((size, size), Image.LANCZOS)


def lines_of(text, face, width):
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and face.getlength(longer) > width:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


def fit(text, sizes, most, bold, width=WIDTH - 2 * EDGE):
    """The largest size at which the text takes no more than `most` lines. The smallest size cuts what is left."""
    for size in sizes:
        lines = lines_of(text, font(size, bold), width)
        if len(lines) <= most and all(font(size, bold).getlength(line) <= width for line in lines):
            return size, lines
    return size, [*lines[:most - 1], lines[most - 1].rstrip(",.") + "…"]


def whole_sentences(text, face, width, most):
    """A rule about who can apply must never be cut in half. Say so when there is more to read."""
    sentences, more = re.split(r"(?<=[.!?])\s+", text), ""
    while len(lines_of(" ".join(sentences) + more, face, width)) > most and len(sentences) > 1:
        sentences.pop()
        more = " See the site for more."
    return lines_of(" ".join(sentences) + more, face, width)


def words(draw, lines, left, top, size, colour, bold=False, space=1.3):
    """Write the lines one below the other, and return where the next thing can start."""
    for line in lines:
        draw.text((left, top), line, font=font(size, bold), fill=colour)
        top += round(size * space)
    return top


def start(width, height, kind, name):
    image = Image.new("RGB", (width, height), WHITE)
    draw = ImageDraw.Draw(image)
    image.paste(logo(72), (EDGE, 44))
    draw.text((EDGE + 92, 80), name, font=font(30, True), fill=INK, anchor="lm")
    label, face = kind.upper(), font(26, True)
    wide = face.getlength(label) + 48
    draw.rounded_rectangle([width - EDGE - wide, 54, width - EDGE, 106], 26, fill=TEAL)
    draw.text((width - EDGE - wide / 2, 80), label, font=face, fill=WHITE, anchor="mm")
    return image, draw


@lru_cache(maxsize=None)
def palette():
    """Every colour used here, and the steps between it and what is behind it. A short list keeps the files small for mobile data."""
    pairs = [(paper, ink) for paper in (WHITE, SOFT) for ink in (TEAL, INK, MUTE, AMBER)]
    pairs += [(WHITE, colour) for _, colour in SQUARES[1:]] + [(WHITE, "#95e3dc"), (WHITE, SOFT)]
    steps = []
    for one, other in pairs:
        (r, g, b), (x, y, z) = ImageColor.getrgb(one), ImageColor.getrgb(other)
        steps += [round(v) for n in range(19) for v in (r + (x - r) * n / 18, g + (y - g) * n / 18, b + (z - b) * n / 18)]
    image = Image.new("P", (1, 1))
    image.putpalette(steps)
    return image


def finish(image):
    return image.quantize(palette=palette(), dither=Image.Dither.NONE)


def closing_colour(deadline):
    return AMBER if deadline.startswith("Closes") else TEAL


def wide_picture(kind, title, funder, amount, deadline, summary, facts, name, site):
    """For link previews. Facebook, WhatsApp and the others only show wide ones there."""
    image, draw = start(WIDTH, HEIGHT, kind, name)
    room = WIDTH - 2 * EDGE
    size, lines = fit(title, (52, 48, 44, 40), 2, True)
    top = words(draw, lines, EDGE, 138, size, TEAL, True, 1.2)
    top = words(draw, fit(funder, (28,), 1, False)[1], EDGE, top + 4, 28, MUTE)
    size, lines = fit(summary, (28, 26, 24), (426 - top) // 34, False)
    words(draw, lines, EDGE, top + 10, size, INK)
    draw.rectangle([0, 442, WIDTH, 572], fill=SOFT)
    size, money = fit(amount, (36, 32, 28, 25), 1, True, 620)
    draw.text((EDGE, 482), money[0], font=font(size, True), fill=INK, anchor="lm")
    size, when = fit(deadline, (34, 30, 26), 1, True, 410)
    draw.text((WIDTH - EDGE, 482), when[0], font=font(size, True), fill=closing_colour(deadline), anchor="rm")
    size, place = fit(f"Where: {facts[0][1]}", (26, 24), 1, False, room)
    draw.text((EDGE, 534), place[0], font=font(size), fill=MUTE, anchor="lm")
    draw.rectangle([0, 572, WIDTH, HEIGHT], fill=TEAL)
    draw.text((EDGE, 601), site, font=font(26, True), fill=WHITE, anchor="lm")
    return finish(image)


def tall_picture(kind, title, funder, amount, deadline, summary, facts, name, site):
    """To save or send as a picture on its own, so it carries the details that a link would lead to."""
    width, height = 1080, 1350
    image, draw = start(width, height, kind, name)
    room, foot = width - 2 * EDGE, height - 84
    size, lines = fit(title, (64, 58, 52), 3, True, room)
    top = words(draw, lines, EDGE, 156, size, TEAL, True, 1.2)
    size, lines = fit(funder, (32, 28), 2, False, room)
    top = words(draw, lines, EDGE, top + 8, size, MUTE) + 26
    size, money = fit(amount, (44, 40, 36, 32), 2, True, room - 56)
    box = 48 + round(size * 1.25) * len(money) + 48
    draw.rounded_rectangle([EDGE, top, width - EDGE, top + box], 20, fill=SOFT)
    below = words(draw, money, EDGE + 28, top + 22, size, INK, True, 1.25)
    draw.text((EDGE + 28, below + 4), deadline, font=font(34, True), fill=closing_colour(deadline))
    top += box + 30
    # The largest size at which the summary and every fact fit above the foot.
    for size in (32, 30, 28, 26, 24):
        gap = round(size * 0.7)
        about = lines_of(summary, font(size), room)
        rows = [(label, whole_sentences(text, font(size), room - 250, 6) if label == NOTE else fit(text, (size,), 4, True, room - 250)[1]) for label, text in facts]
        need = len(about) * round(size * 1.35) + gap + sum(len(lines) * round(size * 1.3) + gap for _, lines in rows)
        if top + need <= foot - 20:
            break
    else:
        while rows and top + need > foot - 20:  # Leave out the last facts rather than cut one in half.
            need -= len(rows.pop()[1]) * round(size * 1.3) + gap
    spare = min(26, max(0, (foot - 20 - top - need) // (len(rows) + 1)))
    top = words(draw, about, EDGE, top, size, INK, False, 1.35) + gap + spare
    for label, lines in rows:
        draw.text((EDGE, top), label, font=font(size), fill=MUTE)
        top = words(draw, lines, EDGE + 250, top, size, INK, label != NOTE) + gap + spare
    draw.rectangle([0, foot, width, height], fill=TEAL)
    draw.text((EDGE, foot + 42), site, font=font(32, True), fill=WHITE, anchor="lm")
    return finish(image)
