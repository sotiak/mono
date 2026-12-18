"""Integration tests for the Natto faces."""

import math
import tomllib

import pytest
from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import Image, ImageDraw, ImageFont

from common.paths import CONFIG, DIST, INPUT
from natto.build import (
    FAMILY,
    FILE_PREFIX,
    ITALIC_STYLES,
    OPERATOR_AXIS_RATIO,
    OPERATOR_GLYPHS,
    STYLE_LABELS,
    STYLES,
    fit_japanese,
    italic_degrees,
    japanese_config,
    japanese_donors,
    lower_f_crossbar,
    shear_latin,
    version,
    weights,
)

CFG = tomllib.loads(CONFIG.read_text())
WEIGHTS = weights(CFG)
GLYPHS = CFG["glyphs"]
LATIN = "aAgG0O@WIl1"
ITALIC_LATIN = "aAgG0O@WIl1mxH"
UPRIGHT_STYLES = [style for style in STYLES if style not in ITALIC_STYLES]


def test_family_and_cell():
    for style, nominal in STYLES.items():
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            cmap = font.getBestCmap()
            half = font["hmtx"][cmap[32]][0]
            assert half == 600
            assert font["OS/2"].xAvgCharWidth == half
            assert font["head"].unitsPerEm == 1000
            assert font["hmtx"][cmap[ord("日")]][0] == 2 * half
            assert font["hmtx"][cmap[ord("ｶ")]][0] == half
            assert font["name"].getDebugName(1) == FAMILY
            assert font["name"].getDebugName(2) == STYLE_LABELS[style]
            assert font["name"].getDebugName(3) == f"{version()};{FILE_PREFIX}-{style}"
            assert font["name"].getDebugName(4) == f"{FAMILY} {STYLE_LABELS[style]}"
            assert font["name"].getDebugName(6) == f"{FILE_PREFIX}-{style}"
            assert font["name"].getDebugName(16) == FAMILY
            assert font["name"].getDebugName(17) == STYLE_LABELS[style]
            assert font["OS/2"].usWeightClass == nominal
            assert font["head"].flags & (1 << 3)
            assert font["glyf"][cmap[ord("a")]].program.getBytecode()
            assert not font["glyf"][cmap[ord("日")]].program.getBytecode()
            tags = {record.FeatureTag for record in font["GSUB"].table.FeatureList.FeatureRecord}
            assert {"calt", "ss20"} <= tags
            assert "ss19" not in tags
            assert "ss01" not in tags


def test_style_flags_and_stat():
    for style in STYLES:
        italic = style in ITALIC_STYLES
        bold = STYLES[style] == 700
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            os2 = font["OS/2"]
            head = font["head"]
            post = font["post"]
            assert bool(os2.fsSelection & 0x01) == italic
            assert bool(os2.fsSelection & 0x20) == bold
            assert bool(os2.fsSelection & 0x40) == (not bold and not italic)
            assert bool(head.macStyle & 1) == bold
            assert bool(head.macStyle & 2) == italic
            if italic:
                assert post.italicAngle == -italic_degrees(CFG)
                slope = math.degrees(math.atan2(font["hhea"].caretSlopeRun, 1000))
                assert slope == pytest.approx(italic_degrees(CFG), abs=0.1)
            else:
                assert post.italicAngle == 0
            axes = {axis.AxisTag for axis in font["STAT"].table.DesignAxisRecord.Axis}
            assert axes == {"wght", "ital"}


def test_operator_glyphs_share_a_centre():
    for style in STYLES:
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            cmap = font.getBestCmap()
            glyf = font["glyf"]
            axis = glyf[cmap[ord("x")]].yMax * OPERATOR_AXIS_RATIO
            centres = []
            for char in OPERATOR_GLYPHS:
                glyph = glyf[cmap[ord(char)]]
                glyph.recalcBounds(glyf)
                centres.append((glyph.yMin + glyph.yMax) / 2)
            for centre in centres:
                assert centre == pytest.approx(axis, abs=1)


def test_latin_outlines_match_noto():
    for style in UPRIGHT_STYLES:
        weight = WEIGHTS[style]
        with (
            TTFont(INPUT / "NotoSansMono-VF.ttf") as vf,
            TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font,
        ):
            instance = instantiateVariableFont(vf, {"wght": weight, "wdth": 100}, inplace=False)
            cmap = font.getBestCmap()
            donor_cmap = instance.getBestCmap()
            for char in LATIN:
                target = cmap[ord(char)]
                source = donor_cmap[ord(char)]
                points = font["glyf"][target].getCoordinates(font["glyf"])[0]
                donor_points = instance["glyf"][source].getCoordinates(instance["glyf"])[0]
                assert [tuple(round(v) for v in point) for point in points] == [
                    tuple(round(v) for v in point) for point in donor_points
                ], char
                assert font["hmtx"][target] == instance["hmtx"][source], char


def test_italic_outlines_are_sheared():
    degrees = italic_degrees(CFG)
    slant = math.tan(math.radians(degrees))
    for style in ITALIC_STYLES:
        weight = WEIGHTS[style]
        with (
            TTFont(INPUT / "NotoSansMono-VF.ttf") as base_vf,
            TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font,
        ):
            base = instantiateVariableFont(base_vf, {"wght": weight, "wdth": 100}, inplace=False)
            shear_latin(base, 600, slant)
            cmap = font.getBestCmap()
            base_cmap = base.getBestCmap()
            for char in "aAgG0O@WIl1mxHé":
                target = cmap[ord(char)]
                source = base_cmap[ord(char)]
                actual = font["glyf"][target]
                expected = base["glyf"][source]
                assert actual.numberOfContours == expected.numberOfContours, char
                assert list(actual.getCoordinates(font["glyf"])[0]) == list(
                    expected.getCoordinates(base["glyf"])[0]
                ), char
                assert font["hmtx"][target] == base["hmtx"][source], char
            # Flattening every outline leaves no upright composites in italic faces.
            assert all(font["glyf"][name].numberOfContours >= 0 for name in cmap.values())


def test_f_crossbar_is_lowered():
    for style in STYLES:
        weight = WEIGHTS[style]
        with (
            TTFont(INPUT / "NotoSansMono-VF.ttf") as base_vf,
            TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font,
        ):
            base = instantiateVariableFont(base_vf, {"wght": weight, "wdth": 100}, inplace=False)
            lower_f_crossbar(base, base.getBestCmap())
            if style in ITALIC_STYLES:
                shear_latin(base, 600, math.tan(math.radians(italic_degrees(CFG))))
            cmap = font.getBestCmap()
            base_cmap = base.getBestCmap()
            actual = font["glyf"][cmap[ord("f")]]
            expected = base["glyf"][base_cmap[ord("f")]]
            actual_points = actual.getCoordinates(font["glyf"])[0]
            expected_points = expected.getCoordinates(base["glyf"])[0]
            assert actual.numberOfContours == expected.numberOfContours
            assert [tuple(point) for point in actual_points] == [
                (otRound(x), otRound(y)) for x, y in expected_points
            ]
            assert font["hmtx"][cmap[ord("f")]] == base["hmtx"][base_cmap[ord("f")]]


def test_japanese_matches_noto_sans_jp():
    scale, shift, regular_weight, bold_weight = japanese_config(CFG)
    slant = math.tan(math.radians(italic_degrees(CFG)))
    for style in STYLES:
        shear = slant if style in ITALIC_STYLES else 0
        path, donor_weight = japanese_donors(style, regular_weight, bold_weight)[0]
        with (
            TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as natto,
            TTFont(path) as variable,
        ):
            donor = instantiateVariableFont(variable, {"wght": donor_weight}, inplace=False)
            natto_cmap = natto.getBestCmap()
            donor_cmap = donor.getBestCmap()
            em = natto["head"].unitsPerEm
            src_em = donor["head"].unitsPerEm
            for char in "日あア、。「」Ａ０":
                target = natto_cmap[ord(char)]
                source = donor_cmap[ord(char)]
                width = natto["hmtx"][target][0]
                expected, lsb = fit_japanese(
                    donor, source, scale * em / src_em, shift, width, shear
                )
                expected.recalcBounds(natto["glyf"])
                assert list(natto["glyf"][target].getCoordinates(natto["glyf"])[0]) == list(
                    expected.coordinates
                ), char
                assert natto["glyf"][target].endPtsOfContours == expected.endPtsOfContours, char
                assert natto["hmtx"][target] == (width, lsb), char


def test_texture_healing():
    for style in STYLES:
        path = DIST / f"{FILE_PREFIX}-{style}.ttf"
        with TTFont(path) as font:
            glyf = font["glyf"]
            features = font["GSUB"].table.FeatureList.FeatureRecord
            calt = next(record for record in features if record.FeatureTag == "calt")
            assert calt.Feature.LookupCount > 0
            for base in ("i", "l", "t", "m"):
                for suffix in (".tlh.left", ".tlh.right", ".tlh.both"):
                    alternate = f"{base}{suffix}"
                    assert alternate in glyf, alternate
                    assert font["hmtx"][alternate][0] == font["hmtx"][base][0]
                    # Generated alternates must be hinted so calt does not
                    # shift text off the grid-fitted baseline.
                    assert glyf[alternate].program.getBytecode(), alternate
            for base in ("i", "l", "t"):
                source = glyf[base]
                source.recalcBounds(glyf)
                shrunk = glyf[f"{base}.tlh.left"]
                shrunk.recalcBounds(glyf)
                assert shrunk.xMax < source.xMax, base
        raster = ImageFont.truetype(path, 32, layout_engine=ImageFont.Layout.RAQM)
        for text in ("im", "mimi", "tm", "mt"):
            assert bytes(raster.getmask(text)) != bytes(raster.getmask(text, features=["-calt"])), (
                text
            )
            assert raster.getlength(text) == raster.getlength(text, features=["-calt"])


def _stem_width(font, name, y):
    glyf = font["glyf"]
    points, ends, _ = glyf[name].getCoordinates(glyf)
    intersections = []
    start = 0
    for end in ends:
        count = end - start + 1
        for offset in range(count):
            x1, y1 = points[start + offset]
            x2, y2 = points[start + (offset + 1) % count]
            if (y1 <= y < y2) or (y2 <= y < y1):
                intersections.append(x1 + (x2 - x1) * (y - y1) / (y2 - y1))
        start = end + 1
    intersections.sort()
    assert len(intersections) == 2, name
    return intersections[1] - intersections[0]


def test_texture_healing_keeps_stem_weight():
    for style in STYLES:
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            for base in ("i", "l", "t"):
                for y in (250, 350):
                    expected = _stem_width(font, base, y)
                    for suffix in (".tlh.left", ".tlh.right", ".tlh.both"):
                        assert _stem_width(font, f"{base}{suffix}", y) == pytest.approx(
                            expected, abs=1
                        )


def test_texture_healing_alternates_shift_in_expected_directions():
    for style in STYLES:
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            glyf = font["glyf"]
            for base in ("i", "l", "t"):
                source = glyf[base]
                left = glyf[f"{base}.tlh.left"]
                right = glyf[f"{base}.tlh.right"]
                both = glyf[f"{base}.tlh.both"]
                for glyph in (source, left, right, both):
                    glyph.recalcBounds(glyf)
                assert left.xMin == source.xMin
                assert left.xMax < source.xMax
                assert right.xMin > source.xMin
                assert right.xMax == source.xMax
                assert both.xMin > source.xMin
                assert both.xMax < source.xMax
            source = glyf["m"]
            left = glyf["m.tlh.left"]
            right = glyf["m.tlh.right"]
            both = glyf["m.tlh.both"]
            for glyph in (source, left, right, both):
                glyph.recalcBounds(glyf)
            assert left.xMin < source.xMin
            assert left.xMax == source.xMax
            assert right.xMin == source.xMin
            assert right.xMax > source.xMax
            assert both.xMin < source.xMin
            assert both.xMax > source.xMax


def _stem_bands(font, name, y):
    glyf = font["glyf"]
    points, ends, _ = glyf[name].getCoordinates(glyf)
    intersections = []
    start = 0
    for end in ends:
        count = end - start + 1
        for offset in range(count):
            x1, y1 = points[start + offset]
            x2, y2 = points[start + (offset + 1) % count]
            if (y1 <= y < y2) or (y2 <= y < y1):
                intersections.append(x1 + (x2 - x1) * (y - y1) / (y2 - y1))
        start = end + 1
    intersections.sort()
    assert len(intersections) == 6, name
    return [
        intersections[index + 1] - intersections[index] for index in range(0, len(intersections), 2)
    ]


def test_texture_healing_keeps_m_stem_weight():
    for style in STYLES:
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            for y in (250, 350):
                expected = _stem_bands(font, "m", y)
                for suffix in (".tlh.left", ".tlh.right", ".tlh.both"):
                    assert _stem_bands(font, f"m{suffix}", y) == pytest.approx(expected, abs=2)


def _stem_gaps(font, name, y):
    glyf = font["glyf"]
    points, ends, _ = glyf[name].getCoordinates(glyf)
    intersections = []
    start = 0
    for end in ends:
        count = end - start + 1
        for offset in range(count):
            x1, y1 = points[start + offset]
            x2, y2 = points[start + (offset + 1) % count]
            if (y1 <= y < y2) or (y2 <= y < y1):
                intersections.append(x1 + (x2 - x1) * (y - y1) / (y2 - y1))
        start = end + 1
    intersections.sort()
    assert len(intersections) == 6, name
    return [
        intersections[2] - intersections[1],
        intersections[4] - intersections[3],
    ]


def test_texture_healing_keeps_m_counters_balanced():
    for style in STYLES:
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            for y in (250, 350):
                for suffix in (".tlh.left", ".tlh.right", ".tlh.both"):
                    gaps = _stem_gaps(font, f"m{suffix}", y)
                    assert gaps[0] == pytest.approx(gaps[1], abs=2), (style, suffix)


def _m_stem_centers(font, name, y):
    glyf = font["glyf"]
    points, ends, _ = glyf[name].getCoordinates(glyf)
    intersections = []
    start = 0
    for end in ends:
        count = end - start + 1
        for offset in range(count):
            x1, y1 = points[start + offset]
            x2, y2 = points[start + (offset + 1) % count]
            if (y1 <= y < y2) or (y2 <= y < y1):
                intersections.append(x1 + (x2 - x1) * (y - y1) / (y2 - y1))
        start = end + 1
    intersections.sort()
    assert len(intersections) == 6, name
    return [(intersections[index] + intersections[index + 1]) / 2 for index in (0, 2, 4)]


def test_texture_healing_m_stem_shifts_match_0xproto():
    for style in STYLES:
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            for y in (250, 350):
                base_centers = _m_stem_centers(font, "m", y)
                for suffix, factors in (
                    (".tlh.left", (-1, -0.5, 0)),
                    (".tlh.right", (0, 0.5, 1)),
                    (".tlh.both", (-1, 0, 1)),
                ):
                    centers = _m_stem_centers(font, f"m{suffix}", y)
                    shifts = [
                        center - original
                        for center, original in zip(centers, base_centers, strict=True)
                    ]
                    grow = max(abs(shifts[0]), abs(shifts[2]))
                    assert shifts == pytest.approx([factor * grow for factor in factors], abs=2), (
                        style,
                        suffix,
                    )


def _ink_rows(raster, text, features, columns):
    image = Image.new("L", (240, 80), 0)
    ImageDraw.Draw(image).text((4, 40), text, fill=255, font=raster, features=features, anchor="ls")
    advance = raster.getlength("0")
    left = int(4 + advance * columns[0])
    right = int(4 + advance * columns[1])
    pixels = image.load()
    rows = [y for y in range(80) for x in range(left, right) if pixels[x, y]]
    return (min(rows), max(rows)) if rows else None


def test_generated_texture_healing_glyphs_snap_like_text():
    for style in STYLES:
        raster = ImageFont.truetype(
            DIST / f"{FILE_PREFIX}-{style}.ttf", 12, layout_engine=ImageFont.Layout.RAQM
        )
        # Texture Healing alternates must stay on the same rows as the bases.
        assert _ink_rows(raster, "xix", [], (1, 2)) == _ink_rows(raster, "xix", ["-calt"], (1, 2))


def test_family_vertical_metrics():
    metrics = set()
    for style in STYLES:
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            os2 = font["OS/2"]
            metrics.add(
                (
                    font["hhea"].ascent,
                    font["hhea"].descent,
                    font["hhea"].lineGap,
                    os2.sTypoAscender,
                    os2.sTypoDescender,
                    os2.usWinAscent,
                    os2.usWinDescent,
                )
            )
    assert len(metrics) == 1


def test_visible_space_and_nerd_icons():
    visible = GLYPHS.get("visible_fullwidth_space", False)
    for style in STYLES:
        path = DIST / f"{FILE_PREFIX}-{style}.ttf"
        raster = ImageFont.truetype(path, 32, layout_engine=ImageFont.Layout.RAQM)
        assert bool(raster.getmask("　").getbbox()) == visible
        assert bool(raster.getmask("　", features=["-ss20"]).getbbox()) == visible
        assert bool(raster.getmask("　", features=["ss20"]).getbbox()) != visible
        assert raster.getlength("　") == raster.getlength("0") * 2
        if GLYPHS.get("nerd_icons"):
            with TTFont(path) as font:
                cmap = font.getBestCmap()
                nerd = [cp for cp, name in cmap.items() if name.startswith("nerd")]
                assert nerd
                assert font["hmtx"][cmap[nerd[0]]][0] == 600
