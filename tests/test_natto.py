"""Integration tests for the Natto faces."""

import math
import tomllib

import pytest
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
LIGATURE_SEQUENCES = ("->", "=>", "==", "!=", "::", "||", "&&", "<=>", "</")


def test_family_and_cell():
    for style, nominal in STYLES.items():
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            cmap = font.getBestCmap()
            half = font["hmtx"][cmap[32]][0]
            assert half == 600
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
            assert {"calt", "ss19", "ss20"} <= tags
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


def test_japanese_matches_mplus1():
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


def test_japanese_falls_back_to_biz():
    scale, shift, regular_weight, bold_weight = japanese_config(CFG)
    slant = math.tan(math.radians(italic_degrees(CFG)))
    for style in STYLES:
        shear = slant if style in ITALIC_STYLES else 0
        path = japanese_donors(style, regular_weight, bold_weight)[1][0]
        with (
            TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as natto,
            TTFont(path) as donor,
        ):
            natto_cmap = natto.getBestCmap()
            donor_cmap = donor.getBestCmap()
            em = natto["head"].unitsPerEm
            src_em = donor["head"].unitsPerEm
            # Halfwidth katakana and supplementary kanji are BIZ-only.
            for char in "ｶﾅ㐂":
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


def test_spacing_ligatures():
    for style in STYLES:
        path = DIST / f"{FILE_PREFIX}-{style}.ttf"
        with TTFont(path) as font:
            cmap = font.getBestCmap()
            half = font["hmtx"][cmap[32]][0]
            table = font["GSUB"].table
            ss19 = next(
                record for record in table.FeatureList.FeatureRecord if record.FeatureTag == "ss19"
            )
            assert ss19.Feature.LookupCount == 1
            lookup = table.LookupList.Lookup[ss19.Feature.LookupListIndex[0]]
            assert lookup.LookupType == 4
            for sequence in LIGATURE_SEQUENCES:
                names = [cmap[ord(char)] for char in sequence]
                ligatures = [
                    lig
                    for subtable in lookup.SubTable
                    for lig in subtable.ligatures.get(names[0], [])
                ]
                ligature = next(
                    (lig for lig in ligatures if list(lig.Component) == names[1:]), None
                )
                assert ligature is not None, sequence
                assert ligature.LigGlyph == "lig." + "_".join(names)
                assert font["hmtx"][ligature.LigGlyph][0] == half * len(sequence)
                # Ligature glyphs are hinted like their components, so ss19
                # does not shift text off the grid-fitted baseline.
                assert font["glyf"][ligature.LigGlyph].program.getBytecode(), sequence
        raster = ImageFont.truetype(path, 32, layout_engine=ImageFont.Layout.RAQM)
        for sequence in LIGATURE_SEQUENCES:
            default = bytes(raster.getmask(sequence))
            assert default == bytes(raster.getmask(sequence, features=["-ss19"])), sequence
            assert default != bytes(raster.getmask(sequence, features=["ss19"])), sequence
            assert (
                abs(raster.getlength(sequence, features=["ss19"]) - raster.getlength(sequence))
                <= 0.25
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


def test_generated_glyphs_snap_like_text():
    for style in STYLES:
        raster = ImageFont.truetype(
            DIST / f"{FILE_PREFIX}-{style}.ttf", 12, layout_engine=ImageFont.Layout.RAQM
        )
        # The ligature and the two separate "=" glyphs must share the same rows.
        assert _ink_rows(raster, "x==", ["-ss19"], (1, 3)) == _ink_rows(
            raster, "x==", ["ss19"], (1, 3)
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
