"""English labels for bitmaps with baked-in Japanese text.

Each spec: (clear box x0, y0, x1, y1 of the Japanese label, English text, align, anchor x).
The box is filled with the panel's background colour, then the English is drawn on the same text row.
Boxes come from tools/imgtext.py label detection (VERIFIED against the original images, 2026-12-07).
"""
FACE, PX = "Tahoma", 11          # same face as the game's code-drawn text (patched from MS Gothic)
INK, BG = 0, 25                  # palette indexes in these panels: black text on grey (VERIFIED)

RESOURCE_BITMAPS = {
    # Info window background (364x240)
    218: [
        ((11, 11, 47, 22), "City name", "left", 11),
        ((187, 11, 217, 22), "Type", "left", 187),
        ((187, 31, 211, 42), "Funds", "left", 187),
        ((195, 58, 254, 70), "Rating Chart", "left", 195),
        ((11, 59, 47, 70), "River name", "left", 11),
        ((256, 73, 279, 84), "Population", "center", 267),
        ((196, 105, 220, 116), "Safety", "right", 220),
        ((316, 105, 340, 116), "Wildlife", "left", 314),
        ((12, 106, 47, 117), "Population", "left", 12),
        ((197, 166, 221, 177), "Growth", "right", 221),
        ((316, 165, 340, 176), "Water", "left", 316),
        ((250, 195, 286, 206), "Approval", "center", 267),
        ((13, 227, 40, 236), "(weeks)", "left", 13, "Small Fonts", 9),
    ],
    # Budget window background (400x408)
    221: [
        ((17, 15, 78, 28), "This term", "left", 17),
        ((218, 15, 278, 28), "Last term", "left", 218),
        ((17, 42, 116, 54), "Facility Costs (yen)", "left", 17),  # grid cells drop " yen" (build.apply_budget_grid)
        ((17, 60, 53, 72), "Facility", "left", 17),
        ((104, 60, 152, 72), "Construction", "left", 104),
        ((200, 60, 248, 72), "Removal", "left", 200),
        ((297, 60, 345, 72), "Maintenance", "left", 297),
        ((17, 78, 53, 90), "Canal", "left", 17),
        ((17, 96, 53, 108), "Intake weir", "left", 17),
        ((17, 114, 53, 126), "Water plant", "left", 17),
        ((17, 132, 65, 144), "Purification", "left", 17),
        ((17, 150, 77, 162), "Sewage plant", "left", 17),
        ((17, 168, 41, 180), "Levee", "left", 17),
        ((17, 186, 53, 198), "Retarding basin", "left", 17),
        ((17, 204, 89, 216), "Nature reserve", "left", 17),
        ((17, 222, 41, 234), "Tree planting", "left", 17),
        ((17, 240, 41, 252), "Floating island", "left", 17),
        ((17, 258, 40, 270), "Dam", "left", 17),
        ((17, 276, 53, 288), "Floodway", "left", 17),
        ((17, 303, 41, 315), "Total", "left", 17),
        ((17, 339, 89, 351), "Facility costs", "left", 17),
        ((17, 357, 89, 369), "Survey costs", "left", 17),
        ((17, 384, 65, 396), "Total costs", "left", 17),
        ((218, 384, 278, 396), "Funds", "left", 218),
    ],
    # Graph options panel (296x144)
    268: [
        ((182, 18, 207, 30), "Environment", "left", 182),
        ((183, 43, 207, 55), "Water", "left", 183),      # "Water level" + "Very high" overlapped the value
        ((183, 67, 207, 79), "Population", "left", 183),
        ((183, 91, 207, 103), "Price", "left", 183),     # land price; "Land price" + "Very cheap" overlapped
        ((182, 115, 207, 127), "Approval", "left", 182),
    ],
}


# ---- photo / artwork bitmaps: anti-aliased English drawn by tools/imgpaint.py (palette kept) ----
WHITE, INKD = (251, 251, 251), (11, 11, 11)
_card = {"font": "arialbd.ttf", "color": WHITE, "outline": (INKD, 1), "align": "center"}


_CARD_JP = {1: (80, 145), 2: (48, 176), 3: (60, 163), 4: (54, 170)}  # x extent of the Japanese title


def _map_card(n, title):
    x0, x1 = _CARD_JP[n]
    return [("inpaint", (89, 56, 134, 69)), ("inpaint", (x0, 101, x1, 124)),
            ("text", 112, 62, f"MAP {n}", dict(_card, px=12)),
            ("text", 112, 112, title, dict(_card, px=20, max_w=206))]


_head = {"font": "arialbd.ttf", "px": 12, "color": WHITE}
_CREDIT_HEADS = [(3, 14, "Executive Producers"), (75, 86, "Producers"), (147, 158, "Director"),
                 (201, 212, "Lead Programmer"), (255, 266, "Programmers"), (345, 356, "Lead Artist"),
                 (399, 410, "Visuals & Graphics"), (489, 500, "Music & Sound Effects"),
                 (561, 572, "Playtest Coordinator"), (615, 626, "Coordinator"),
                 (705, 716, "With heartfelt thanks from all the staff...")]
_CREDIT_NAMES = [21, 39, 93, 111, 165, 219, 273, 291, 309, 363, 417, 435, 453, 507, 525, 579, 633]  # row tops
_credits = []
for y0, y1, t in _CREDIT_HEADS:
    _credits += [("fill", (40, y0 - 2, 320, y1 + 2), (0, 0, 0)), ("text", 48, (y0 + y1) / 2 + 0.5, t, _head)]
for y0 in _CREDIT_NAMES:   # drop the kanji names, keep the original romaji and move it left under the heading
    _credits += [("fill", (56, y0 - 2, 134, y0 + 15), (0, 0, 0)), ("move", (136, y0 - 2, 300, y0 + 15), -72, 0, (0, 0, 0))]

PAINT_BITMAPS = {
    294: _map_card(1, "Development"),
    295: _map_card(2, "Unspoiled Town"),
    296: _map_card(3, "Disaster Ready"),
    297: _map_card(4, "Clear Stream"),
    # title-screen logo: remove the katakana reading under "River-ty" (it only spells the name)
    298: [("fill", (253, 151, 341, 164), WHITE)],
    # startup splash: logo reading, copyright-association box, and the no-rental notice
    502: [("clear", (221, 107, 301, 118), WHITE, 12),
          ("fill", (41, 248, 119, 271), WHITE), ("fill", (5, 271, 119, 279), WHITE),
          ("text", 42, 254, "Protected by", {"font": "arial.ttf", "px": 10, "color": INKD}),
          ("text", 42, 264, "copyright law.", {"font": "arial.ttf", "px": 10, "color": INKD}),
          ("text", 62, 275, "ACCS Japan", {"font": "arial.ttf", "px": 9, "color": INKD, "align": "center"}),
          ("inpaint", (0, 284, 150, 320)),
          ("text", 4, 290, "Unauthorized copying, rental,", {"font": "arialbd.ttf", "px": 10, "color": WHITE, "outline": (INKD, 1)}),
          ("text", 4, 301, "or resale of this software", {"font": "arialbd.ttf", "px": 10, "color": WHITE, "outline": (INKD, 1)}),
          ("text", 4, 312, "is strictly prohibited.", {"font": "arialbd.ttf", "px": 10, "color": WHITE, "outline": (INKD, 1)})],
    # 1024x768 background: the embossed katakana reading in the corner logo, replaced with matching texture
    454: [("patch", (788, 655, 926, 672), (20, 380, 640, 760))],
    # wildlife guide: shown over a species that has vanished from the map
    449: [("fill", (30, 104, 290, 136), (0, 0, 0)),
          ("text", 160, 119, "No longer found in this area",
           {"font": "arialbi.ttf", "px": 18, "grad": ((255, 190, 190), (204, 55, 55)), "shadow": (1, 1, (63, 29, 8)), "align": "center"})],
    # end credits (scrolling)
    503: _credits,
}

PAINT_FILES = {
    # wildlife guide page when nothing has been recorded yet (only the left ~320 px is visible in the guide)
    "Data/zu999.bmp": [("fill", (20, 78, 320, 110), WHITE), ("fill", (50, 126, 320, 170), WHITE),
                       ("text", 31, 94, "No wildlife recorded yet",
                        {"font": "timesbi.ttf", "px": 24, "grad": ((255, 190, 190), (204, 55, 55)), "shadow": (1, 1, INKD)}),
                       ("text", 58, 139, "Carry out a wildlife survey to",
                        {"font": "arialbd.ttf", "px": 13, "color": (47, 45, 189)}),
                       ("text", 58, 158, "record the creatures you find.",
                        {"font": "arialbd.ttf", "px": 13, "color": (47, 45, 189)})],
}
