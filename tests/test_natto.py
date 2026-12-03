"""Integration tests for the Natto faces."""

import tomllib

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import ImageFont

from common.font import centered
from common.paths import CONFIG, DIST, INPUT
from natto.build import FAMILY, FILE_PREFIX, STYLES, version, weights

CFG = tomllib.loads(CONFIG.read_text())
WEIGHTS = weights(CFG)
GLYPHS = CFG["glyphs"]
LATIN = "aAgG0O@WIl1"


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
            assert font["name"].getDebugName(2) == style
            assert font["name"].getDebugName(3) == f"{version()};{FILE_PREFIX}-{style}"
            assert font["name"].getDebugName(6) == f"{FILE_PREFIX}-{style}"
            assert font["OS/2"].usWeightClass == nominal
            assert bool(font["head"].macStyle & 1) == (nominal == 700)
            assert font["head"].flags & (1 << 3)
            assert font["glyf"][cmap[ord("a")]].program.getBytecode()
            assert not font["glyf"][cmap[ord("日")]].program.getBytecode()
            tags = {record.FeatureTag for record in font["GSUB"].table.FeatureList.FeatureRecord}
            assert "ss20" in tags
            assert "ss19" not in tags
            assert "ss01" not in tags


def test_latin_outlines_match_noto():
    for style, weight in WEIGHTS.items():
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


def test_japanese_matches_biz():
    cfg = CFG["japanese"]
    scale, shift = cfg["scale"], cfg["baseline_shift"]
    for style in STYLES:
        with (
            TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as natto,
            TTFont(INPUT / f"BIZUDGothic-{style}.ttf") as donor,
        ):
            natto_cmap = natto.getBestCmap()
            donor_cmap = donor.getBestCmap()
            em = natto["head"].unitsPerEm
            src_em = donor["head"].unitsPerEm
            for char in "日あア、。「」ｶﾅＡ０":
                target = natto_cmap[ord(char)]
                source = donor_cmap[ord(char)]
                width = natto["hmtx"][target][0]
                expected, lsb = centered(donor, source, scale * em / src_em, shift, width)
                expected.recalcBounds(natto["glyf"])
                assert list(natto["glyf"][target].getCoordinates(natto["glyf"])[0]) == list(
                    expected.coordinates
                ), char
                assert natto["glyf"][target].endPtsOfContours == expected.endPtsOfContours, char
                assert natto["hmtx"][target] == (width, lsb), char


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
