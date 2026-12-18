"""Integration tests for the Sotiak Mono variable fonts."""

import math
import tomllib

import pytest
from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

from common.font import font_revision
from common.paths import CONFIG, DIST
from sotiak.build import (
    FAMILY,
    FILE_PREFIX,
    STYLE_LABELS,
    VARIABLE_FILES,
    WEIGHT_NAMES,
    WEIGHTS,
    italic_degrees,
    project_version,
    style_for_weight,
)

CFG = tomllib.loads(CONFIG.read_text())
VARIABLE_FONTS = [(italic, DIST / path) for italic, path in VARIABLE_FILES.items()]
SAMPLE = "aAgG0O@WI1é日あア、。「」Ａ０"


def test_variable_style_names():
    assert style_for_weight("Regular", False) == "Regular"
    assert style_for_weight("Regular", True) == "Italic"
    assert style_for_weight("Bold", False) == "Bold"
    assert style_for_weight("Bold", True) == "BoldItalic"


def test_variable_metadata():
    for italic, path in VARIABLE_FONTS:
        style = "Italic" if italic else "Regular"
        with TTFont(path) as font:
            fvar = font["fvar"]
            axes = [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in fvar.axes]
            assert axes == [("wght", 300.0, 400.0, 900.0)]
            assert font["name"].getDebugName(fvar.axes[0].axisNameID) == "Weight"
            assert len(fvar.instances) == len(WEIGHTS)
            weights = []
            for instance in fvar.instances:
                assert set(instance.coordinates) == {"wght"}
                weight = otRound(instance.coordinates["wght"])
                weights.append(weight)
                weight_name = WEIGHT_NAMES[weight]
                instance_style = style_for_weight(weight_name, italic)
                assert (
                    font["name"].getDebugName(instance.subfamilyNameID)
                    == STYLE_LABELS[instance_style]
                )
                assert (
                    font["name"].getDebugName(instance.postscriptNameID)
                    == f"{FILE_PREFIX}-{instance_style}"
                )
            assert sorted(weights) == sorted(WEIGHTS.values())

            segments = font["avar"].segments["wght"]
            assert {key: round(value, 4) for key, value in segments.items()} == {
                -1.0: -1.0,
                0.0: 0.0,
                1.0: 1.0,
            }

            version = project_version()
            assert font["OS/2"].xAvgCharWidth == 600
            assert font["name"].getDebugName(1) == FAMILY
            assert font["name"].getDebugName(2) == style
            assert font["name"].getDebugName(3) == f"{version};{FILE_PREFIX}-{style}"
            assert font["name"].getDebugName(4) == f"{FAMILY} {style}"
            assert font["name"].getDebugName(5) == f"Version {font_revision(version):.4f}"
            assert font["name"].getDebugName(6) == f"{FILE_PREFIX}-{style}"
            assert font["name"].getDebugName(16) == FAMILY
            assert font["name"].getDebugName(17) == style
            assert font["head"].fontRevision == pytest.approx(
                font_revision(version), abs=0.5 / 65536
            )

            os2 = font["OS/2"]
            head = font["head"]
            post = font["post"]
            assert os2.usWeightClass == 400
            assert bool(os2.fsSelection & 0x01) == italic
            assert not os2.fsSelection & 0x20
            assert bool(os2.fsSelection & 0x40) == (not italic)
            assert os2.fsSelection & 0x80
            assert not head.macStyle & 1
            assert bool(head.macStyle & 2) == italic
            if italic:
                assert post.italicAngle == -italic_degrees(CFG)
                slope = math.degrees(math.atan2(font["hhea"].caretSlopeRun, 1000))
                assert slope == pytest.approx(italic_degrees(CFG), abs=0.1)
            else:
                assert post.italicAngle == 0

            stat = font["STAT"].table
            stat_axes = [axis.AxisTag for axis in stat.DesignAxisRecord.Axis]
            assert stat_axes == ["wght", "ital"]
            weight_values = []
            ital_values = []
            for value in stat.AxisValueArray.AxisValue:
                if stat_axes[value.AxisIndex] == "wght":
                    weight_values.append(
                        (
                            value.Value,
                            font["name"].getDebugName(value.ValueNameID),
                            bool(value.Flags & 0x2),
                        )
                    )
                else:
                    ital_values.append(value.Value)
            assert weight_values == [
                (weight, name, weight == 400) for name, weight in WEIGHTS.items()
            ]
            assert ital_values == [1 if italic else 0]

            assert "gvar" in font
            assert "HVAR" in font
            assert "MVAR" in font
            assert font["GDEF"].table.Version >= 0x00010003
            assert font["GDEF"].table.VarStore is not None


def test_variable_hinting():
    for italic, path in VARIABLE_FONTS:
        with TTFont(path) as font:
            cmap = font.getBestCmap()
            assert font["head"].flags & (1 << 3)
            assert font["glyf"][cmap[ord("a")]].program.getBytecode()
            assert not font["glyf"][cmap[ord("日")]].program.getBytecode()
            bases = (
                ("i.italic", "l.italic", "t", "m.italic")
                if italic
                else ("i.mono", "l.mono", "t", "m")
            )
            for base in bases:
                for suffix in (".tlh.left", ".tlh.right", ".tlh.both"):
                    alternate = f"{base}{suffix}"
                    assert alternate in font["glyf"]
                    assert font["glyf"][alternate].program.getBytecode()


def test_variable_instances_match_static_masters():
    for italic, path in VARIABLE_FONTS:
        with TTFont(path) as variable:
            for weight_name, weight in WEIGHTS.items():
                style = style_for_weight(weight_name, italic)
                instance = instantiateVariableFont(variable, {"wght": weight}, inplace=False)
                with TTFont(DIST / f"{FILE_PREFIX}-{style}.ttf") as static:
                    assert instance.getBestCmap() == static.getBestCmap()
                    cmap = instance.getBestCmap()
                    for char in SAMPLE:
                        target = cmap[ord(char)]
                        glyph = instance["glyf"][target]
                        static_glyph = static["glyf"][target]
                        assert glyph.numberOfContours == static_glyph.numberOfContours, char
                        points = glyph.getCoordinates(instance["glyf"])[0]
                        static_points = static_glyph.getCoordinates(static["glyf"])[0]
                        # Named locations are quantized to F2Dot14 in gvar, so an
                        # instance can differ from its static master by a unit or two.
                        for (x, y), (static_x, static_y) in zip(points, static_points, strict=True):
                            assert abs(x - static_x) <= 2, char
                            assert abs(y - static_y) <= 2, char
                        advance, lsb = instance["hmtx"][target]
                        static_advance, static_lsb = static["hmtx"][target]
                        assert advance == static_advance, char
                        assert abs(lsb - static_lsb) <= 1, char


def test_variable_interpolation_is_linear_between_masters():
    for _, path in VARIABLE_FONTS:
        with TTFont(path) as variable:
            instances = {
                weight: instantiateVariableFont(variable, {"wght": weight}, inplace=False)
                for weight in (300, 350, 400)
            }
            cmap = instances[400].getBestCmap()
            for char in "a日":
                points = {}
                for weight, instance in instances.items():
                    glyph = instance["glyf"][cmap[ord(char)]]
                    points[weight] = glyph.getCoordinates(instance["glyf"])[0]
                expected = [
                    ((light[0] + regular[0]) / 2, (light[1] + regular[1]) / 2)
                    for light, regular in zip(points[300], points[400], strict=True)
                ]
                for (expected_x, expected_y), (actual_x, actual_y) in zip(
                    expected, points[350], strict=True
                ):
                    assert abs(actual_x - expected_x) <= 1, char
                    assert abs(actual_y - expected_y) <= 1, char


def test_variable_features():
    for italic, path in VARIABLE_FONTS:
        with TTFont(path) as font:
            records = font["GSUB"].table.FeatureList.FeatureRecord
            tags = {record.FeatureTag for record in records}
            assert {"calt", "dlig", "ss01", "ss19", "ss20"} <= tags
            rvrn = next(record for record in records if record.FeatureTag == "rvrn")
            mapping = {}
            for index in rvrn.Feature.LookupListIndex:
                for subtable in font["GSUB"].table.LookupList.Lookup[index].SubTable:
                    if hasattr(subtable, "mapping"):
                        mapping.update(subtable.mapping)
            if italic:
                assert mapping.get("a") == "a.italic"
                assert mapping.get("i") == "i.italic"
            else:
                assert mapping.get("i") == "i.mono"
                assert "a" not in mapping
            bases = (
                ("i.italic", "l.italic", "t", "m.italic")
                if italic
                else ("i.mono", "l.mono", "t", "m")
            )
            for base in bases:
                for suffix in (".tlh.left", ".tlh.right", ".tlh.both"):
                    assert f"{base}{suffix}" in font["glyf"]
