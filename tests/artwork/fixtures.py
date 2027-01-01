"""Original synthetic fixtures with predictable pixels. Never publish these."""

from io import BytesIO

from PIL import Image, ImageDraw

from tools.artwork.storage import digest
from tools.artwork.sync import Entry

COLORS = ["#fb3577", "#18c4ed", "#a986ff"]
MARKS = ["#41f992", "#ffb122", "#ed4343"]
CLUBS = ["BOS", "DEN", "CHI"]
# The app accepts a club only when its code and franchise ID agree.
TEAMS = [1610612738, 1610612743, 1610612741]


def artwork(index=0, mark=False):
    n = 800
    image = Image.new("RGBA", (n, n))
    d = ImageDraw.Draw(image)
    if mark:
        d.polygon(
            [(400, 24), (744, 200), (704, 555), (400, 780), (96, 555), (56, 200)], MARKS[index]
        )
        d.polygon(
            [(400, 103), (664, 238), (628, 522), (400, 689), (172, 522), (136, 238)], "#182131"
        )
        for i in range(index + 1):
            x = 355 + 110 * i - index * 55
            d.polygon([(x + 40, 235), (x + 120, 235), (x + 40, 530), (x - 40, 530)], MARKS[index])
    else:
        tone = [(170, 91, 60), (229, 164, 119), (110, 65, 46)][index]
        shadow = tuple(c * 2 // 3 for c in tone)
        d.polygon(
            [
                (28, 800),
                (58, 650),
                (96, 611),
                (312, 534),
                (488, 534),
                (704, 611),
                (742, 650),
                (772, 800),
            ],
            tone,
        )
        d.rectangle((309, 423, 491, 674), shadow)
        d.polygon(
            [(136, 596), (285, 543), (400, 660), (515, 543), (664, 596), (631, 800), (169, 800)],
            COLORS[index],
        )
        d.line([(276, 548), (400, 673), (524, 548)], "white", 23)
        d.line([(276, 581), (400, 706), (524, 581)], "#16263a", 13)
        for x in [220, 580]:
            d.ellipse((x - 34, 294, x + 34, 402), tone)
        for i in range(105):
            d.rounded_rectangle(
                (210 + i, 66 + i, 590 - i, 545 - i),
                radius=148 - i,
                fill=tuple(min(255, c + i // 3) for c in tone),
            )
        d.polygon(
            [
                (229, 312),
                (195, 171),
                (242, 62),
                (432, 22),
                (571, 72),
                (609, 174),
                (567, 309),
                (549, 194),
                (449, 157),
                (268, 193),
            ],
            "#182131",
        )
        if index == 1:
            d.rounded_rectangle((200, 125, 600, 187), 20, COLORS[index])
        for x in [318, 482]:
            d.ellipse((x - 12, 298, x + 12, 324), "#182131")
            d.line([(x - 42, 270), (x + 42, 273)], "#182131", 15)
        d.line([(400, 320), (379, 385), (410, 385)], shadow, 10)
        d.arc((340, 395, 460, 460), 10, 170, "#291d21", 10)
    buf = BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def entry(folder, index=0, mark=False, **changes):
    path = folder / f"fixture-{index}-{mark}.png"
    data = artwork(index, mark)
    path.write_bytes(data)
    return Entry(
        **(
            dict(
                player=0 if mark else index + 1,
                team=TEAMS[index],
                club=CLUBS[index],
                season="2025-26",
                source=path.name,
                rights="Original test fixture",
                acquire=True,
                display=True,
                export=True,
                approved=digest(data),
            )
            | changes
        )
    )
