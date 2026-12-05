"""Integration tests on the four serialized faces."""

import tempfile
import tomllib
import unicodedata
import unittest
from pathlib import Path

from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

from common.font import font_revision, make_glyph, normalize_overlap, sanitize_glyph_name
from common.paths import CONFIG, DIST, INPUT
from sotiak.build import (
    FAMILY,
    FILE_PREFIX,
    PROTO_LOWER,
    STYLE_LABELS,
    STYLES,
    build_face,
    height_factor,
    project_version,
    source_paths,
)
from sotiak.embolden import embolden
from sotiak.glyphs import VARIANTS

CFG = tomllib.loads(CONFIG.read_text())
SOTIAK = CFG["sotiak"]
JP = SOTIAK["japanese"]
GLYPHS = CFG["glyphs"]
CELL = SOTIAK["cell_width"]
LOWER = SOTIAK["lowercase_scale"]
CAP = SOTIAK["capital_scale"]
LATIN_STRENGTH = SOTIAK["latin_strength"]
VERSION = project_version()


def reshape_points(points, factor, scale_x=True, ends=None, flags=None):
    """Apply the build's cell narrowing, height scaling and stem emboldening."""
    scale = CELL / 600
    moved = [
        (
            otRound(CELL / 2 + scale * (x - 300)) if scale_x else x,
            otRound(y * factor),
        )
        for x, y in points
    ]
    if not LATIN_STRENGTH:
        return moved
    if ends is None:
        ends = [len(moved) - 1]
    if flags is None:
        flags = [1] * len(moved)
    glyph = make_glyph(moved, ends, flags)
    try:
        embolden(glyph, LATIN_STRENGTH, 0)
    except ValueError:
        return moved
    return list(glyph.coordinates)


ROWS = [
    ("const 合計 = 配列[0] + 42;", 26),
    ("if (値 != 0) { return 値; }", 27),
    ("|AB|CD|EF|GH|", 13),
    ("|日　本|日  本|", 15),
    ("|Ａ|ｶﾅ|09|。|", 13),
]


def render(style, image, y):
    raster = ImageFont.truetype(
        DIST / f"{FILE_PREFIX}-{style}.ttf", 32, layout_engine=ImageFont.Layout.RAQM
    )
    draw = ImageDraw.Draw(image)
    draw.text((26, y), style.replace("BoldItalic", "Bold Italic"), font=raster, fill="#366070")
    cell = raster.getlength("0")
    for row, (line, cells) in enumerate(ROWS):
        top = y + 52 + row * 48
        for i in range(cells + 1):
            x = round(26 + i * cell)
            draw.line((x, top, x, top + 40), fill="#dce5e6")
        draw.text((26, top + 30), line, font=raster, fill="#15232b", anchor="ls")
    return raster


def feature(font, tag):
    for record in font["GSUB"].table.FeatureList.FeatureRecord:
        if record.FeatureTag == tag:
            return record.Feature
    return None


def substitution(font, tag):
    record = feature(font, tag)
    assert record is not None and record.LookupListIndex
    lookup = font["GSUB"].table.LookupList.Lookup[record.LookupListIndex[0]]
    return lookup.SubTable[0].mapping


class FontTests(unittest.TestCase):
    def test_sources_layout_and_tables(self):
        for style, weight in STYLES.items():
            with (
                self.subTest(style=style),
                TTFont(INPUT / f"Iosevka-{style}.ttf") as base,
                TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf", checkChecksums=2) as out,
            ):
                out.ensureDecompiled()
                order = out.getGlyphOrder()
                base_order = base.getGlyphOrder()
                base_cmap = base.getBestCmap()
                base_half = base["hmtx"][base_cmap[32]][0]
                half = out["hmtx"][out.getBestCmap()[32]][0]
                self.assertEqual(base_half, 600)
                self.assertEqual(half, CELL)
                self.assertEqual(
                    order[: len(base_order)], [sanitize_glyph_name(n) for n in base_order]
                )
                self.assertEqual(len(order), out["maxp"].numGlyphs)
                self.assertEqual(set(order), set(out["hmtx"].metrics))
                self.assertEqual(out["head"].unitsPerEm, base["head"].unitsPerEm)
                for tag in ("GPOS", "GDEF"):
                    self.assertEqual(tag in out, tag in base, tag)
                    if tag in base:
                        self.assertEqual(base.reader[tag], out.reader[tag], tag)
                # Hint tables are regenerated for the narrowed/scaled outlines.
                for tag in ("prep", "cvt ", "fpgm", "gasp"):
                    self.assertEqual(tag in out, tag in base, tag)

                base_table = base["GSUB"].table
                out_table = out["GSUB"].table
                base_tags = {record.FeatureTag for record in base_table.FeatureList.FeatureRecord}
                out_tags = {record.FeatureTag for record in out_table.FeatureList.FeatureRecord}
                expected_tags = base_tags | {"ss19", "ss20"}
                if style in ("Italic", "BoldItalic"):
                    expected_tags.add("ss01")
                self.assertEqual(out_tags, expected_tags)
                self.assertGreater(feature(out, "calt").LookupCount, 0)
                self.assertEqual(feature(out, "ss19").LookupCount, 1)
                self.assertNotEqual(feature(out, "ss19").LookupListIndex, [])
                if style in ("Italic", "BoldItalic"):
                    script = {out.getBestCmap()[ord(char)]: f"{char}.ss01" for char in "fklrsoO"}
                    self.assertEqual(substitution(out, "ss01"), script)
                    for char in "fklrsoO":
                        name = f"{char}.ss01"
                        self.assertIn(name, order)
                        self.assertEqual(out["hmtx"][name][0], half)
                        glyph = out["glyf"][name]
                        self.assertGreaterEqual(glyph.xMin, 0)
                        self.assertLessEqual(glyph.xMax, half)
                        reference = "h" if char in "fkl" else char
                        self.assertAlmostEqual(
                            glyph.yMax,
                            out["glyf"][out.getBestCmap()[ord(reference)]].yMax,
                            delta=16,
                            msg=char,
                        )
                else:
                    self.assertIsNone(feature(out, "ss01"))
                ss19 = out_table.LookupList.Lookup[feature(out, "ss19").LookupListIndex[0]]
                self.assertEqual(ss19.LookupType, 4)
                for sequence in ("->", "<-", "=>", "==", "!=", "::", "||", "&&", "<=>"):
                    names = [out.getBestCmap()[ord(char)] for char in sequence]
                    ligature = next(
                        lig
                        for table in ss19.SubTable
                        for lig in table.ligatures.get(names[0], [])
                        if [names[0], *lig.Component] == names
                    )
                    self.assertEqual(ligature.LigGlyph, "lig." + "_".join(names))
                    lig = out["glyf"][ligature.LigGlyph]
                    self.assertEqual(out["hmtx"][ligature.LigGlyph][0], half * len(sequence))
                    self.assertGreaterEqual(lig.xMin, 0)
                    self.assertLessEqual(lig.xMax, half * len(sequence))
                    self.assertEqual(
                        lig.numberOfContours,
                        sum(
                            len(out["glyf"][name].getCoordinates(out["glyf"])[1]) for name in names
                        ),
                    )
                marker = (
                    "ideographicSpaceBlank"
                    if GLYPHS.get("visible_fullwidth_space")
                    else "ideographicSpaceMarker"
                )
                self.assertEqual(substitution(out, "ss20"), {out.getBestCmap()[0x3000]: marker})
                self.assertGreater(
                    len(out_table.LookupList.Lookup), len(base_table.LookupList.Lookup)
                )
                hybrid = {"a", "f", "y", "g"} if style in ("Italic", "BoldItalic") else set()
                proto = {"v", "V", "w", "W", "A", "e", "c", "s"}
                flat_t = {"t"}
                wider = {"r"}
                serifs = {"i", "j", "dotlessi", "uni0237"}
                hanging_m = {"M"}
                cursive_k = {"k"} if hybrid else set()
                shoulders = {"n", "h"} if style in ("Regular", "Bold") else set()
                affected = (
                    set(hybrid)
                    | proto
                    | flat_t
                    | wider
                    | serifs
                    | hanging_m
                    | cursive_k
                    | shoulders
                )
                # a/f/y are direct copies in italic and can match the base once
                # their hints are restored; the donor checks cover them.
                rebuilt = proto | flat_t | wider | serifs | hanging_m | cursive_k | shoulders
                if hybrid:
                    rebuilt.add("g")
                    with TTFont(INPUT / f"Iosevka-{style}True.ttf") as donor:
                        donor_cmap = donor.getBestCmap()
                        for char in "ay":
                            target = base_cmap[ord(char)]
                            source = donor_cmap[ord(char)]
                            points, ends, flags = donor["glyf"][source].getCoordinates(
                                donor["glyf"]
                            )
                            glyph = out["glyf"][target]
                            factor = height_factor(ord(char), LOWER, CAP)
                            self.assertEqual(
                                list(glyph.coordinates),
                                reshape_points(points, factor, ends=ends, flags=flags),
                                target,
                            )
                            self.assertEqual(glyph.endPtsOfContours, list(ends), target)
                            self.assertEqual(out["hmtx"][target][0], half)
                changed = True
                while changed:
                    changed = False
                    for name in base_order:
                        glyph = base["glyf"][name]
                        if (
                            glyph.numberOfContours < 0
                            and name not in affected
                            and any(c.glyphName in affected for c in glyph.components)
                        ):
                            affected.add(name)
                            changed = True
                composites = {name for name in base_order if base["glyf"][name].isComposite()}
                decomposed = {
                    name
                    for name in composites
                    if any(c.glyphName in composites for c in base["glyf"][name].components)
                }
                self.assertTrue(decomposed)
                name_to_cp = {}
                for cp, name in base_cmap.items():
                    name_to_cp.setdefault(name, cp)
                narrow = CELL / base_half
                for name in base_order:
                    out_name = sanitize_glyph_name(name)
                    base_glyph = base["glyf"][name]
                    out_glyph = out["glyf"][out_name]
                    normalize_overlap(base_glyph)
                    normalize_overlap(out_glyph)
                    self.assertEqual(
                        out["hmtx"][out_name][0],
                        otRound(base["hmtx"][name][0] * narrow),
                        name,
                    )
                    if name in affected:
                        if name in rebuilt:
                            self.assertNotEqual(
                                base_glyph.compile(base["glyf"]),
                                out_glyph.compile(out["glyf"]),
                                name,
                            )
                    elif name in decomposed:
                        self.assertFalse(out_glyph.isComposite(), name)
                    elif base_glyph.numberOfContours > 0 and out_glyph.numberOfContours > 0:
                        cp = name_to_cp.get(name)
                        if cp is not None:
                            points, ends, flags = base_glyph.getCoordinates(base["glyf"])
                            self.assertEqual(
                                list(out_glyph.coordinates),
                                reshape_points(
                                    points,
                                    height_factor(cp, LOWER, CAP),
                                    scale_x=base["hmtx"][name][0] != 0,
                                    ends=ends,
                                    flags=flags,
                                ),
                                name,
                            )

                cmap = out.getBestCmap()
                donor_points = set()
                for path in source_paths(style):
                    with TTFont(path) as donor:
                        donor_points.update(donor.getBestCmap())
                if GLYPHS.get("nerd_icons"):
                    with TTFont(INPUT / "NerdSymbols.ttf") as donor:
                        for cp, name in donor.getBestCmap().items():
                            if (
                                unicodedata.category(chr(cp)) == "Co"
                                and donor["glyf"][name].numberOfContours
                            ):
                                donor_points.add(cp)
                                if cmap[cp].startswith("nerd"):
                                    self.assertEqual(out["hmtx"][cmap[cp]][0], half)
                                    glyph = out["glyf"][cmap[cp]]
                                    self.assertGreaterEqual(glyph.xMin, 0)
                                    self.assertLessEqual(glyph.xMax, half)
                self.assertEqual(set(cmap), donor_points | set(base_cmap))
                widened = {
                    cp
                    for cp, name in base_cmap.items()
                    if unicodedata.east_asian_width(chr(cp)) in {"W", "F"}
                    and base["hmtx"][name][0] == base_half
                }
                for cp, name in base_cmap.items():
                    expected = f"wide{cp:04X}" if cp in widened else sanitize_glyph_name(name)
                    self.assertEqual(cmap[cp], expected, hex(cp))
                for table in out["cmap"].tables:
                    if table.format == 14:
                        for pairs in table.uvsDict.values():
                            for cp, name in pairs:
                                self.assertIn(cp, cmap)
                                if name:
                                    self.assertIn(name, out["hmtx"].metrics)
                                    self.assertEqual(out["hmtx"][name][0], out["hmtx"][cmap[cp]][0])
                    else:
                        self.assertEqual(
                            table.cmap,
                            {cp: n for cp, n in cmap.items() if table.format == 12 or cp <= 0xFFFF},
                        )
                names = out["name"]
                self.assertEqual(names.getDebugName(1), FAMILY)
                self.assertEqual(names.getDebugName(2), STYLE_LABELS[style])
                self.assertEqual(names.getDebugName(3), f"{VERSION};{FILE_PREFIX}-{style}")
                self.assertEqual(names.getDebugName(5), f"Version {font_revision(VERSION):.4f}")
                self.assertEqual(names.getDebugName(6), f"{FILE_PREFIX}-{style}")
                self.assertAlmostEqual(
                    out["head"].fontRevision, font_revision(VERSION), delta=0.5 / 65536
                )
                self.assertEqual(out["OS/2"].usWeightClass, weight)
                self.assertEqual(bool(out["head"].macStyle & 1), weight == 700)
                self.assertEqual(bool(out["OS/2"].fsSelection & 32), weight == 700)
                self.assertEqual(out["head"].macStyle, base["head"].macStyle)
                self.assertEqual(out["OS/2"].fsSelection, base["OS/2"].fsSelection)
                self.assertEqual(out["post"].italicAngle, base["post"].italicAngle)
                axes = [axis.AxisTag for axis in out["STAT"].table.DesignAxisRecord.Axis]
                self.assertEqual(axes, ["wght", "ital"])
                for cp, name in cmap.items():
                    width = out["hmtx"][name][0]
                    self.assertIn(width, (0, half, half * 2), hex(cp))
                    if width and unicodedata.east_asian_width(chr(cp)) in {"W", "F"}:
                        self.assertEqual(width, 2 * half, hex(cp))
                for ch in "ｱｶﾅ ABC09!=":
                    self.assertEqual(out["hmtx"][cmap[ord(ch)]][0], half)
                for ch in "漢字あア、。「」Ａ０　":
                    self.assertEqual(out["hmtx"][cmap[ord(ch)]][0], 2 * half)

    def test_rebuilt_glyphs_keep_hinting(self):
        for style in STYLES:
            with (
                self.subTest(style=style),
                TTFont(INPUT / f"Iosevka-{style}.ttf") as base,
                TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as out,
            ):
                hinted = {
                    name
                    for name in base.getGlyphOrder()
                    if base["glyf"][name].numberOfContours > 0
                    and base["glyf"][name].program.getBytecode()
                }
                # Iosevka ships i and j as composites; the build flattens both.
                hinted.update(("i", "j"))
                # ttfautohint does not generate programs for unreachable width
                # variants; only require hints for glyphs that remain in cmap.
                reachable = set(out.getBestCmap().values())
                for name in hinted:
                    if ".WWID" in name or ".NWID" in name:
                        continue
                    out_name = sanitize_glyph_name(name)
                    glyph = out["glyf"][out_name]
                    if out_name in reachable and glyph.numberOfContours > 0:
                        self.assertTrue(glyph.program.getBytecode(), f"{style}: {name}")

    def test_generated_glyphs_keep_hinting(self):
        for style in STYLES:
            with self.subTest(style=style), TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
                glyf = font["glyf"]
                generated = [
                    name
                    for name in font.getGlyphOrder()
                    if name.startswith("lig.") or ".tlh." in name or name.endswith(".ss01")
                ]
                self.assertGreater(len(generated), 0)
                for name in generated:
                    self.assertTrue(glyf[name].program.getBytecode(), f"{style}: {name}")

    def test_ots_overlap_flag(self):
        for style in STYLES:
            with self.subTest(style=style), TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
                for name in font.getGlyphOrder():
                    glyph = font["glyf"][name]
                    if glyph.numberOfContours > 0 and glyph.flags:
                        later = [i for i, flag in enumerate(glyph.flags) if i and flag & 0x40]
                        self.assertEqual(later, [], name)

    def test_family_vertical_metrics(self):
        metrics = {}
        for style in STYLES:
            with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
                os2 = font["OS/2"]
                metrics[style] = (
                    font["hhea"].ascent,
                    font["hhea"].descent,
                    font["hhea"].lineGap,
                    os2.sTypoAscender,
                    os2.sTypoDescender,
                    os2.sTypoLineGap,
                    os2.usWinAscent,
                    os2.usWinDescent,
                )
        self.assertEqual(len(set(metrics.values())), 1, metrics)

    def test_f_keeps_lower_crossbar(self):
        """f keeps Iosevka's crossbar below the t/i/j x-height."""
        for style in STYLES:
            donor = (
                f"Iosevka-{style}True.ttf"
                if style in ("Italic", "BoldItalic")
                else f"Iosevka-{style}.ttf"
            )
            with (
                self.subTest(style=style),
                TTFont(INPUT / donor) as source,
                TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font,
            ):
                source_f = source["glyf"][source.getBestCmap()[ord("f")]]
                target_f = font["glyf"][font.getBestCmap()[ord("f")]]
                points, ends, flags = source_f.getCoordinates(source["glyf"])
                self.assertEqual(
                    [tuple(point) for point in target_f.getCoordinates(font["glyf"])[0]],
                    reshape_points(
                        points, height_factor(ord("f"), LOWER, CAP), ends=ends, flags=flags
                    ),
                )

    def test_proto_glyphs_fit_cell(self):
        for style in STYLES:
            with self.subTest(style=style), TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
                glyf = font["glyf"]
                cmap = font.getBestCmap()
                half = font["hmtx"][cmap[32]][0]
                x_height = glyf[cmap[ord("x")]].yMax
                cap_height = glyf[cmap[ord("H")]].yMax
                for char in "vVwWA":
                    name = cmap[ord(char)]
                    glyph = glyf[name]
                    glyph.recalcBounds(glyf)
                    self.assertEqual(font["hmtx"][name][0], half, char)
                    self.assertAlmostEqual(
                        (glyph.xMin + glyph.xMax) / 2, half / 2, delta=1, msg=char
                    )
                    if char in "VwWA":
                        self.assertGreaterEqual(glyph.xMax - glyph.xMin, half * 0.8, char)
                    if char in "vw":
                        self.assertEqual(glyph.yMax, x_height, char)
                    else:
                        self.assertEqual(glyph.yMax, cap_height, char)
                    self.assertEqual(glyph.yMin, 0, char)

    def test_proto_lower_fit_cell(self):
        for style in STYLES:
            with self.subTest(style=style), TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
                glyf = font["glyf"]
                cmap = font.getBestCmap()
                half = font["hmtx"][cmap[32]][0]
                x_height = glyf[cmap[ord("x")]].yMax
                for char in PROTO_LOWER:
                    glyph = glyf[cmap[ord(char)]]
                    glyph.recalcBounds(glyf)
                    self.assertEqual(font["hmtx"][cmap[ord(char)]][0], half, char)
                    self.assertAlmostEqual(
                        (glyph.xMin + glyph.xMax) / 2, half / 2, delta=1, msg=char
                    )
                    self.assertGreater(glyph.yMax, x_height, char)
                    self.assertLessEqual(glyph.yMax, x_height + 10, char)
                    self.assertLess(glyph.yMin, 0, char)

    def test_italic_k_is_cursive(self):
        factor = height_factor(ord("k"), LOWER, CAP)
        for style in ("Italic", "BoldItalic"):
            with self.subTest(style=style), TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
                glyph = font["glyf"][font.getBestCmap()[ord("k")]]
                points, ends, _ = glyph.getCoordinates(font["glyf"])
                spec = VARIANTS[style]["k"]
                self.assertEqual(
                    [tuple(point) for point in points],
                    reshape_points(spec["points"], factor, ends=spec["ends"], flags=spec["flags"]),
                )
                self.assertEqual(list(ends), spec["ends"])

    def test_u_keeps_straight_right_stem(self):
        """u keeps Iosevka's Consolas-like foot instead of a rounded bottom."""
        for style in STYLES:
            with (
                self.subTest(style=style),
                TTFont(INPUT / f"Iosevka-{style}.ttf") as base,
                TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as out,
            ):
                source = base["glyf"][base.getBestCmap()[ord("u")]]
                target = out["glyf"][out.getBestCmap()[ord("u")]]
                points, ends, flags = source.getCoordinates(base["glyf"])
                self.assertEqual(
                    [tuple(point) for point in target.getCoordinates(out["glyf"])[0]],
                    reshape_points(
                        points, height_factor(ord("u"), LOWER, CAP), ends=ends, flags=flags
                    ),
                )

    def test_upright_g_is_double_storey(self):
        for style in ("Regular", "Bold"):
            with self.subTest(style=style), TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
                glyph = font["glyf"][font.getBestCmap()[ord("g")]]
                glyph.recalcBounds(font["glyf"])
                self.assertEqual(glyph.numberOfContours, 3)
                self.assertLess(glyph.yMin, 0)

    def test_japanese_italic(self):
        for style, roman in (("Italic", "Regular"), ("BoldItalic", "Bold")):
            with (
                TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as italic,
                TTFont(DIST / f"{FILE_PREFIX}-{roman}.ttf") as upright,
            ):
                for ch in "日あカ。、ｱ":
                    a = italic["glyf"][italic.getBestCmap()[ord(ch)]]
                    b = upright["glyf"][upright.getBestCmap()[ord(ch)]]
                    if JP.get("italic_degrees", 8) >= 1:
                        self.assertNotEqual(a.coordinates, b.coordinates, ch)
                        self.assertGreaterEqual(a.xMin, 0)
                        self.assertLessEqual(
                            a.xMax, italic["hmtx"][italic.getBestCmap()[ord(ch)]][0]
                        )
                    elif JP.get("italic_degrees", 8) == 0 and (
                        style == "BoldItalic"
                        or JP.get("italic_strength", 0) == JP.get("regular_strength", 0)
                    ):
                        self.assertEqual(a.coordinates, b.coordinates, ch)

    def test_render(self):
        sheet = Image.new("RGB", (660, 311 * len(STYLES) + 10), "#fafcfb")
        for i, style in enumerate(STYLES):
            raster = render(style, sheet, 12 + i * 311)
            visible = GLYPHS.get("visible_fullwidth_space", False)
            self.assertEqual(bool(raster.getmask("　").getbbox()), visible)
            self.assertEqual(bool(raster.getmask("　", features=["-ss20"]).getbbox()), visible)
            self.assertEqual(bool(raster.getmask("　", features=["ss20"]).getbbox()), not visible)
            self.assertEqual(raster.getlength("　", features=["ss20"]), raster.getlength("　"))
            with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as face:
                marker = face["glyf"]["ideographicSpaceMarker"]
                half = face["hmtx"][face.getBestCmap()[32]][0]
                self.assertEqual(marker.numberOfContours, 8)
                self.assertEqual(marker.xMin + marker.xMax, 2 * half)
                glyf = face["glyf"]
                for base, alternate in (("m", "m.tlh.both"), ("i", "i.tlh.left")):
                    source = glyf[base]
                    changed = glyf[alternate]
                    if base == "m":
                        # Texture Healing moves the outer stems without rescaling them:
                        # every point of the left stem shifts by the same amount.
                        points = source.getCoordinates(glyf)[0]
                        moved = changed.getCoordinates(glyf)[0]
                        band = [
                            index
                            for index, (x, _) in enumerate(points)
                            if x < source.xMin + 0.2 * (source.xMax - source.xMin)
                        ]
                        deltas = {round(moved[index][0] - points[index][0]) for index in band}
                        self.assertLessEqual(max(deltas) - min(deltas), 1)
                        self.assertLess(max(deltas), 0)
                        self.assertLess(changed.xMin, source.xMin)
                        self.assertGreater(changed.xMax, source.xMax)
                    else:
                        self.assertAlmostEqual(changed.xMin, source.xMin, delta=1)
                        self.assertLess(changed.xMax, source.xMax)
                        self.assertEqual(face["hmtx"][alternate][0], face["hmtx"][base][0])
                # i/l/t shrink from one side, matching 0xProto's Texture Healing.
                for base in ("i", "l", "t"):
                    source = glyf[base]
                    changed = glyf[f"{base}.tlh.left"]
                    source.recalcBounds(glyf)
                    changed.recalcBounds(glyf)
                    self.assertAlmostEqual(changed.xMin, source.xMin, delta=1, msg=base)
                    self.assertLess(changed.xMax, source.xMax, base)
                    self.assertEqual(face["hmtx"][f"{base}.tlh.left"][0], face["hmtx"][base][0])
                # m grows symmetrically: left/right Texture Healing alternates
                # are identical and share the base glyph's ink centre.
                m_base = glyf["m"]
                m_left = glyf["m.tlh.left"]
                m_right = glyf["m.tlh.right"]
                for glyph in (m_base, m_left, m_right):
                    glyph.recalcBounds(glyf)
                self.assertEqual(list(m_left.coordinates), list(m_right.coordinates))
                center = (m_base.xMin + m_base.xMax) / 2
                for alternate in (m_left, m_right):
                    self.assertAlmostEqual((alternate.xMin + alternate.xMax) / 2, center, delta=1)
                    self.assertLess(alternate.xMin, m_base.xMin)
                    self.assertGreater(alternate.xMax, m_base.xMax)
            self.assertIsNone(raster.getmask(" ").getbbox())
            self.assertAlmostEqual(raster.getlength("　"), raster.getlength("  "), delta=0.05)
            for line, cells in ROWS:
                self.assertAlmostEqual(
                    raster.getlength(line), raster.getlength("0") * cells, delta=0.25
                )
            for sequence in ("->", "=>", "==", "!=", "::", "||", "&&", "<=>"):
                self.assertEqual(
                    bytes(raster.getmask(sequence, features=["-ss19"])),
                    bytes(raster.getmask(sequence)),
                    sequence,
                )
                self.assertNotEqual(
                    bytes(raster.getmask(sequence, features=["ss19"])),
                    bytes(raster.getmask(sequence)),
                    sequence,
                )
                self.assertAlmostEqual(
                    raster.getlength(sequence, features=["ss19"]),
                    raster.getlength(sequence),
                    delta=0.25,
                    msg=sequence,
                )
            if style in ("Italic", "BoldItalic"):
                self.assertNotEqual(
                    bytes(raster.getmask("self")),
                    bytes(raster.getmask("self", features=["ss01"])),
                )
                self.assertEqual(
                    raster.getlength("self", features=["ss01"]), raster.getlength("self")
                )
            else:
                self.assertEqual(
                    bytes(raster.getmask("self")),
                    bytes(raster.getmask("self", features=["ss01"])),
                )
            for text in ("im", "ml", "mimi", "lml", "lim", "tm", "mt"):
                self.assertNotEqual(
                    bytes(raster.getmask(text)),
                    bytes(raster.getmask(text, features=["-calt"])),
                    text,
                )
                self.assertEqual(
                    raster.getlength(text),
                    raster.getlength(text, features=["-calt"]),
                    text,
                )
            if GLYPHS.get("nerd_icons"):
                sample = "    󰀄 日本語"
                self.assertAlmostEqual(
                    raster.getlength(sample), raster.getlength("0") * 16, delta=0.25
                )
                self.assertTrue(all(raster.getmask(ch).getbbox() for ch in sample if ch != " "))
                ImageDraw.Draw(sheet).text((200, 12 + i * 311), sample, font=raster, fill="#15232b")
            for line in ("日本語", "ｶﾅ", "Ａ０"):
                self.assertTrue(raster.getmask(line).getbbox())

    def test_opentype_specimen_features(self):
        raster = ImageFont.truetype(
            DIST / f"{FILE_PREFIX}-Regular.ttf", 48, layout_engine=ImageFont.Layout.RAQM
        )
        self.assertNotEqual(
            bytes(raster.getmask("日　本", features=["-ss20"])),
            bytes(raster.getmask("日　本", features=["ss20"])),
        )

    def test_space_feature_with_opposite_default(self):
        visible = not GLYPHS.get("visible_fullwidth_space", False)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"{FILE_PREFIX}-Regular.ttf"
            build_face(
                "Regular",
                path,
                cell_width=CELL,
                lowercase_scale=LOWER,
                capital_scale=CAP,
                latin_strength=LATIN_STRENGTH,
                jp_scale=JP["scale"],
                jp_shift=JP["baseline_shift"],
                jp_regular_weight=JP["regular_weight"],
                jp_bold_weight=JP["bold_weight"],
                visible_space=visible,
                version=VERSION,
            )
            raster = ImageFont.truetype(path, 32, layout_engine=ImageFont.Layout.RAQM)
            self.assertEqual(bool(raster.getmask("　").getbbox()), visible)
            self.assertEqual(bool(raster.getmask("　", features=["ss20"]).getbbox()), not visible)
            self.assertAlmostEqual(
                raster.getlength("　", features=["ss20"]), raster.getlength("  "), delta=0.05
            )


if __name__ == "__main__":
    unittest.main()
