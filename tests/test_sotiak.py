"""Integration tests for the Sotiak Mono faces."""

import contextlib
import math
import tomllib

import pytest
from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import ImageFont

from common.paths import CONFIG, DIST, INPUT
from sotiak.build import (
    FAMILY,
    FILE_PREFIX,
    ITALIC_STYLES,
    JAPANESE_WEIGHTS,
    LATIN_VF,
    STYLE_LABELS,
    STYLES,
    WEIGHT_NAMES,
    fit_japanese,
    italic_degrees,
    japanese_config,
    japanese_weight,
    latin_coordinates,
    legacy_family,
    legacy_style,
    project_version,
    texture_bases,
)

CFG = tomllib.loads(CONFIG.read_text())
GLYPHS = CFG["glyphs"]
LATIN = "aAgG0O@WI1é"
UPRIGHT_STYLES = [style for style in STYLES if style not in ITALIC_STYLES]
HALF = 600


def jis_x_0208():
    """Return the JIS X 0208 repertoire via the EUC-JP codec."""
    chars = set()
    for lead in range(0xA1, 0xFF):
        for trail in range(0xA1, 0xFF):
            with contextlib.suppress(UnicodeDecodeError):
                chars.add(bytes([lead, trail]).decode("euc_jp"))
    return chars


JIS = jis_x_0208()


def test_style_matrix():
    assert len(STYLES) == 14
    assert set(STYLES.values()) == {300, 400, 500, 600, 700, 800, 900}
    assert len(ITALIC_STYLES) == 7
    assert set(JAPANESE_WEIGHTS) == set(WEIGHT_NAMES.values())
    # Legacy family/subfamily pairs must stay unique for RIBBI style linking.
    pairs = {(legacy_family(style), legacy_style(style)) for style in STYLES}
    assert len(pairs) == len(STYLES)


def test_family_and_cell():
    assert "Plex" not in FAMILY
    for style, nominal in STYLES.items():
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            cmap = font.getBestCmap()
            half = font["hmtx"][cmap[32]][0]
            assert half == HALF
            assert font["OS/2"].xAvgCharWidth == half
            assert font["head"].unitsPerEm == 1000
            assert font["hmtx"][cmap[ord("日")]][0] == 2 * half
            assert font["name"].getDebugName(1) == legacy_family(style)
            assert font["name"].getDebugName(2) == legacy_style(style)
            assert font["name"].getDebugName(3) == f"{project_version()};{FILE_PREFIX}-{style}"
            assert font["name"].getDebugName(4) == f"{FAMILY} {STYLE_LABELS[style]}"
            assert font["name"].getDebugName(6) == f"{FILE_PREFIX}-{style}"
            assert font["name"].getDebugName(16) == FAMILY
            assert font["name"].getDebugName(17) == STYLE_LABELS[style]
            assert font["OS/2"].usWeightClass == nominal
            assert font["OS/2"].panose.bProportion == 9
            assert font["head"].flags & (1 << 3)
            assert font["glyf"][cmap[ord("a")]].program.getBytecode()
            assert not font["glyf"][cmap[ord("日")]].program.getBytecode()
            tags = {record.FeatureTag for record in font["GSUB"].table.FeatureList.FeatureRecord}
            # Recursive's stylistic sets and ligatures survive.
            assert {"calt", "dlig", "liga", "ss01", "ss19", "ss20"} <= tags


def test_style_flags_and_stat():
    for style in STYLES:
        italic = style in ITALIC_STYLES
        bold = STYLES[style] == 700
        regular = not bold and not italic
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            os2 = font["OS/2"]
            head = font["head"]
            post = font["post"]
            assert bool(os2.fsSelection & 0x01) == italic
            assert bool(os2.fsSelection & 0x20) == bold
            assert bool(os2.fsSelection & 0x40) == regular
            assert bool(head.macStyle & 1) == bold
            assert bool(head.macStyle & 2) == italic
            if italic:
                assert post.italicAngle == -italic_degrees(CFG)
                slope = math.degrees(math.atan2(font["hhea"].caretSlopeRun, 1000))
                assert slope == pytest.approx(italic_degrees(CFG), abs=0.1)
            else:
                assert post.italicAngle == 0
            stat = font["STAT"].table
            axes = [axis.AxisTag for axis in stat.DesignAxisRecord.Axis]
            assert axes == ["wght", "ital"]
            for value in stat.AxisValueArray.AxisValue:
                if axes[value.AxisIndex] == "wght":
                    assert value.Value == STYLES[style]
                    assert (
                        font["name"].getDebugName(value.ValueNameID) == WEIGHT_NAMES[STYLES[style]]
                    )
                    assert bool(value.Flags & 0x2) == (STYLES[style] == 400)
                else:
                    assert value.Value == (1 if italic else 0)


def test_underline_and_strikeout_metrics_are_uniform():
    metrics = set()
    for style in STYLES:
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            metrics.add(
                (
                    font["post"].underlinePosition,
                    font["post"].underlineThickness,
                    font["OS/2"].yStrikeoutPosition,
                    font["OS/2"].yStrikeoutSize,
                )
            )
    assert len(metrics) == 1


def test_latin_outlines_match_recursive():
    for style in STYLES:
        with (
            TTFont(INPUT / LATIN_VF, recalcTimestamp=False) as source,
            TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font,
        ):
            donor = instantiateVariableFont(
                source, latin_coordinates(style, italic_degrees(CFG)), inplace=False
            )
            cmap = font.getBestCmap()
            donor_cmap = donor.getBestCmap()
            for char in LATIN:
                target = cmap[ord(char)]
                source_name = donor_cmap[ord(char)]
                points = font["glyf"][target].getCoordinates(font["glyf"])[0]
                donor_points = donor["glyf"][source_name].getCoordinates(donor["glyf"])[0]
                assert len(points) == len(donor_points), char
                # Composite component offsets are rounded when the font is
                # compiled, so a point can land one unit away from the donor.
                for point, donor_point in zip(points, donor_points, strict=True):
                    assert abs(point[0] - otRound(donor_point[0])) <= 1, char
                    assert abs(point[1] - otRound(donor_point[1])) <= 1, char
                assert font["hmtx"][target] == donor["hmtx"][source_name], char


def test_japanese_weight_mapping():
    for name in WEIGHT_NAMES.values():
        assert japanese_weight(name) == JAPANESE_WEIGHTS[name]


def test_japanese_matches_mplus3():
    scale, shift = japanese_config(CFG)
    slant = math.tan(math.radians(italic_degrees(CFG)))
    with TTFont(INPUT / "MPLUS3-VF.ttf", recalcTimestamp=False) as variable:
        for style in STYLES:
            donor = instantiateVariableFont(
                variable, {"wght": japanese_weight(style)}, inplace=False
            )
            shear = slant if style in ITALIC_STYLES else 0
            with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
                font_cmap = font.getBestCmap()
                donor_cmap = donor.getBestCmap()
                em = font["head"].unitsPerEm
                src_em = donor["head"].unitsPerEm
                for char in "日あア、。「」Ａ０":
                    target = font_cmap[ord(char)]
                    source = donor_cmap[ord(char)]
                    width = font["hmtx"][target][0]
                    expected, lsb = fit_japanese(
                        donor, source, scale * em / src_em, shift, width, shear
                    )
                    expected.recalcBounds(font["glyf"])
                    assert list(font["glyf"][target].getCoordinates(font["glyf"])[0]) == list(
                        expected.coordinates
                    ), char
                    assert font["glyf"][target].endPtsOfContours == expected.endPtsOfContours, char
                    assert font["hmtx"][target] == (width, lsb), char


def test_italic_japanese_is_sheared():
    scale, shift = japanese_config(CFG)
    slant = math.tan(math.radians(italic_degrees(CFG)))
    with TTFont(INPUT / "MPLUS3-VF.ttf", recalcTimestamp=False) as variable:
        for style in ITALIC_STYLES:
            donor = instantiateVariableFont(
                variable, {"wght": japanese_weight(style)}, inplace=False
            )
            with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
                font_cmap = font.getBestCmap()
                donor_cmap = donor.getBestCmap()
                em = font["head"].unitsPerEm
                src_em = donor["head"].unitsPerEm
                for char in "日あア、。「」":
                    target = font_cmap[ord(char)]
                    source = donor_cmap[ord(char)]
                    width = font["hmtx"][target][0]
                    upright, _ = fit_japanese(donor, source, scale * em / src_em, shift, width, 0)
                    sheared, _ = fit_japanese(
                        donor, source, scale * em / src_em, shift, width, slant
                    )
                    actual = list(font["glyf"][target].getCoordinates(font["glyf"])[0])
                    assert actual == list(sheared.coordinates), char
                    assert actual != list(upright.coordinates), char
                    glyph = font["glyf"][target]
                    glyph.recalcBounds(font["glyf"])
                    assert glyph.xMin >= 0 and glyph.xMax <= width, char


def test_texture_healing_and_recursive_features():
    for style in STYLES:
        path = DIST / f"{FILE_PREFIX}-{style}.ttf"
        with TTFont(path) as font:
            glyf = font["glyf"]
            features = font["GSUB"].table.FeatureList.FeatureRecord
            calt = next(record for record in features if record.FeatureTag == "calt")
            assert calt.Feature.LookupCount > 0
            # rvrn reaches .mono forms upright and .italic forms in italics.
            shrink, expand = texture_bases(style)
            for base in shrink + expand:
                for suffix in (".tlh.left", ".tlh.right", ".tlh.both"):
                    alternate = f"{base}{suffix}"
                    assert alternate in glyf, alternate
                    assert font["hmtx"][alternate][0] == font["hmtx"][base][0]
                    assert glyf[alternate].program.getBytecode(), alternate
        raster = ImageFont.truetype(str(path), 32, layout_engine=ImageFont.Layout.RAQM)
        for text in ("imi", "mimi", "tm"):
            assert bytes(raster.getmask(text)) != bytes(raster.getmask(text, features=["-calt"])), (
                text
            )
            assert raster.getlength(text) == raster.getlength(text, features=["-calt"])
        # Recursive's stylistic sets must survive in the merged font.
        if style in UPRIGHT_STYLES:
            assert bytes(raster.getmask("a")) != bytes(raster.getmask("a", features=["ss01"]))
            assert bytes(raster.getmask("g")) != bytes(raster.getmask("g", features=["ss02"]))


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
        bases = (
            ("i.italic", "l.italic", "t") if style in ITALIC_STYLES else ("i.mono", "l.mono", "t")
        )
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            for base in bases:
                for y in (250, 350):
                    expected = _stem_width(font, base, y)
                    for suffix in (".tlh.left", ".tlh.right", ".tlh.both"):
                        assert _stem_width(font, f"{base}{suffix}", y) == pytest.approx(
                            expected, abs=1
                        )


def test_texture_healing_alternates_shift_in_expected_directions():
    for style in STYLES:
        italic = style in ITALIC_STYLES
        shrink = ("i.italic", "l.italic", "t") if italic else ("i.mono", "l.mono", "t")
        expand = "m.italic" if italic else "m"
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            glyf = font["glyf"]
            for base in shrink:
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
            source = glyf[expand]
            left = glyf[f"{expand}.tlh.left"]
            right = glyf[f"{expand}.tlh.right"]
            both = glyf[f"{expand}.tlh.both"]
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
        base = "m.italic" if style in ITALIC_STYLES else "m"
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            for y in (250, 350):
                expected = _stem_bands(font, base, y)
                for suffix in (".tlh.left", ".tlh.right", ".tlh.both"):
                    assert _stem_bands(font, f"{base}{suffix}", y) == pytest.approx(expected, abs=1)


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
        base = "m.italic" if style in ITALIC_STYLES else "m"
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            for y in (250, 350):
                for suffix in (".tlh.left", ".tlh.right", ".tlh.both"):
                    gaps = _stem_gaps(font, f"{base}{suffix}", y)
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
        base = "m.italic" if style in ITALIC_STYLES else "m"
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            for y in (250, 350):
                base_centers = _m_stem_centers(font, base, y)
                for suffix, factors in (
                    (".tlh.left", (-1, -0.5, 0)),
                    (".tlh.right", (0, 0.5, 1)),
                    (".tlh.both", (-1, 0, 1)),
                ):
                    centers = _m_stem_centers(font, f"{base}{suffix}", y)
                    shifts = [
                        center - original
                        for center, original in zip(centers, base_centers, strict=True)
                    ]
                    grow = max(abs(shifts[0]), abs(shifts[2]))
                    assert shifts == pytest.approx([factor * grow for factor in factors], abs=2), (
                        style,
                        suffix,
                    )


def test_recursive_dlig_is_preserved_and_off_by_default():
    for style in STYLES:
        path = DIST / f"{FILE_PREFIX}-{style}.ttf"
        with TTFont(path) as font:
            records = font["GSUB"].table.FeatureList.FeatureRecord
            dlig = next(record for record in records if record.FeatureTag == "dlig")
            assert dlig.Feature.LookupCount > 0
        raster = ImageFont.truetype(str(path), 40, layout_engine=ImageFont.Layout.RAQM)
        for text in ("->", "<-", "=>", "==", "!=", "&&", "::", "||", "<=>"):
            default = bytes(raster.getmask(text))
            assert default == bytes(raster.getmask(text, features=["-dlig"])), text
            assert default != bytes(raster.getmask(text, features=["dlig"])), text


def test_visible_space_and_nerd_icons():
    visible = GLYPHS.get("visible_fullwidth_space", False)
    for style in STYLES:
        path = DIST / f"{FILE_PREFIX}-{style}.ttf"
        raster = ImageFont.truetype(str(path), 32, layout_engine=ImageFont.Layout.RAQM)
        assert bool(raster.getmask("　").getbbox()) == visible
        assert bool(raster.getmask("　", features=["-ss19"]).getbbox()) == visible
        assert bool(raster.getmask("　", features=["ss19"]).getbbox()) != visible
        assert raster.getlength("　") == raster.getlength("0") * 2
        if GLYPHS.get("nerd_icons"):
            with TTFont(path) as font:
                cmap = font.getBestCmap()
                nerd = [cp for cp, name in cmap.items() if name.startswith("nerd")]
                assert nerd
                assert font["hmtx"][cmap[nerd[0]]][0] == HALF


def test_jis_x_0208_has_the_mplus3_gaps():
    with TTFont(INPUT / LATIN_VF, recalcTimestamp=False) as source:
        latin_cmap = source.getBestCmap()
    with TTFont(INPUT / "MPLUS3-VF.ttf", recalcTimestamp=False) as variable:
        donor = instantiateVariableFont(variable, {"wght": 400}, inplace=False)
        donor_cmap = donor.getBestCmap()
    expected_missing = {
        char for char in JIS if ord(char) not in latin_cmap and ord(char) not in donor_cmap
    }
    for style in STYLES:
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            cmap = font.getBestCmap()
            missing = {char for char in JIS if ord(char) not in cmap}
            # The family follows M PLUS 3's repertoire; no fallback donor is used.
            assert missing == expected_missing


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
    ascent, descent, _, typo_ascent, typo_descent, win_ascent, win_descent = next(iter(metrics))
    assert (ascent, descent) == (950, -250)
    assert (typo_ascent, typo_descent) == (950, -250)
    assert win_ascent >= 950
    assert win_descent >= 250
    for style in STYLES:
        with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as font:
            assert font["OS/2"].fsSelection & 0x80
