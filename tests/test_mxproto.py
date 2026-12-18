"""Integration tests for the mxproto faces."""

import math
import tomllib

from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import ImageFont

from common.font import fit_japanese
from common.paths import CONFIG, DIST, INPUT
from mxproto.build import (
    FAMILY,
    FILE_PREFIX,
    ITALIC_STYLES,
    LATIN_FONTS,
    STYLES,
    italic_degrees,
    japanese_config,
    japanese_donors,
    version,
)

CFG = tomllib.loads(CONFIG.read_text())
GLYPHS = CFG["glyphs"]


def test_family_and_cell():
    assert version(CFG) == "0.1.1"
    for style, weight in STYLES.items():
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            cmap = font.getBestCmap()
            half = font["hmtx"][cmap[32]][0]
            assert half == 620
            assert font["OS/2"].xAvgCharWidth == half
            assert font["head"].unitsPerEm == 1000
            assert font["hmtx"][cmap[ord("日")]][0] == 2 * half
            assert font["name"].getDebugName(1) == FAMILY
            assert font["name"].getDebugName(2) == style
            assert font["name"].getDebugName(3) == f"{version(CFG)};{FILE_PREFIX}-{style}"
            assert font["name"].getDebugName(4) == f"{FAMILY} {style}"
            assert font["name"].getDebugName(6) == f"{FILE_PREFIX}-{style}"
            assert font["name"].getDebugName(16) == FAMILY
            assert font["name"].getDebugName(17) == style
            assert font["OS/2"].usWeightClass == weight
            assert font["head"].flags & (1 << 3)
            assert font["glyf"][cmap[ord("l")]].program.getBytecode()
            assert not font["glyf"][cmap[ord("日")]].program.getBytecode()
            tags = {record.FeatureTag for record in font["GSUB"].table.FeatureList.FeatureRecord}
            assert {"calt", "ss20"} <= tags
            if style in ITALIC_STYLES:
                assert "ss01" in tags
            else:
                assert "ss01" not in tags
            assert "dlig" not in tags
            if GLYPHS.get("nerd_icons"):
                assert 0xE0A0 in cmap
                assert font["hmtx"][cmap[0xE0A0]][0] == half


def test_style_flags_and_stat():
    for style, weight in STYLES.items():
        italic = style in ITALIC_STYLES
        bold = weight == 700
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            os2 = font["OS/2"]
            head = font["head"]
            post = font["post"]
            assert bool(os2.fsSelection & 0x01) == italic
            assert bool(os2.fsSelection & 0x20) == bold
            assert bool(os2.fsSelection & 0x40) == (not bold and not italic)
            assert bool(head.macStyle & 1) == bold
            assert bool(head.macStyle & 2) == italic
            assert post.italicAngle == (-9.0 if italic else 0.0)
            axes = {axis.AxisTag for axis in font["STAT"].table.DesignAxisRecord.Axis}
            assert axes == {"wght", "ital"}


def test_source_latin_matches_0xproto():
    for style in STYLES:
        with (
            TTFont(INPUT / LATIN_FONTS[style]) as source,
            TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font,
        ):
            source_cmap = source.getBestCmap()
            cmap = font.getBestCmap()
            for char in "aAgG0O@WIl1mxHé":
                target = cmap[ord(char)]
                donor = source_cmap[ord(char)]
                points = font["glyf"][target].getCoordinates(font["glyf"])[0]
                donor_points = source["glyf"][donor].getCoordinates(source["glyf"])[0]
                assert len(points) == len(donor_points), char
                for point, donor_point in zip(points, donor_points, strict=True):
                    assert abs(point[0] - otRound(donor_point[0])) <= 1, char
                    assert abs(point[1] - otRound(donor_point[1])) <= 1, char
                assert font["hmtx"][target] == source["hmtx"][donor], char
            assert (
                font["glyf"][cmap[ord("l")]].program.getBytecode()
                == source["glyf"][source_cmap[ord("l")]].program.getBytecode()
            )


def test_japanese_matches_mplus3():
    scale, shift, regular_weight, bold_weight = japanese_config(CFG)
    slant = math.tan(math.radians(italic_degrees(CFG)))
    for style in STYLES:
        shear = slant if style in ITALIC_STYLES else 0
        path, donor_weight = japanese_donors(style, regular_weight, bold_weight)[0]
        with (
            TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as mxproto,
            TTFont(path) as variable,
        ):
            donor = instantiateVariableFont(variable, {"wght": donor_weight}, inplace=False)
            mxproto_cmap = mxproto.getBestCmap()
            donor_cmap = donor.getBestCmap()
            em = mxproto["head"].unitsPerEm
            src_em = donor["head"].unitsPerEm
            for char in "日あア、。「」Ａ０":
                target = mxproto_cmap[ord(char)]
                source = donor_cmap[ord(char)]
                width = mxproto["hmtx"][target][0]
                expected, lsb = fit_japanese(
                    donor, source, scale * em / src_em, shift, width, shear
                )
                expected.recalcBounds(mxproto["glyf"])
                assert list(mxproto["glyf"][target].getCoordinates(mxproto["glyf"])[0]) == list(
                    expected.coordinates
                ), char
                assert mxproto["glyf"][target].endPtsOfContours == expected.endPtsOfContours, char
                assert mxproto["hmtx"][target] == (width, lsb), char


def test_calt_is_preserved_from_0xproto():
    for style in STYLES:
        path = DIST / f"{FILE_PREFIX}-{style}.ttf"
        raster = ImageFont.truetype(path, 32, layout_engine=ImageFont.Layout.RAQM)
        for text in ("->", "im", "mim"):
            assert bytes(raster.getmask(text)) != bytes(raster.getmask(text, features=["-calt"])), (
                style,
                text,
            )
        assert bytes(raster.getmask("->")) == bytes(raster.getmask("->", features=["calt"]))


def test_visible_space_and_nerd_icons():
    visible = GLYPHS.get("visible_fullwidth_space", False)
    for style in STYLES:
        path = DIST / f"{FILE_PREFIX}-{style}.ttf"
        raster = ImageFont.truetype(path, 32, layout_engine=ImageFont.Layout.RAQM)
        assert bool(raster.getmask("　").getbbox()) == visible
        assert bool(raster.getmask("　", features=["-ss20"]).getbbox()) == visible
        assert bool(raster.getmask("　", features=["ss20"]).getbbox()) != visible
        assert raster.getlength("　") == raster.getlength("0") * 2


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
