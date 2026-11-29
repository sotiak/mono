"""Build the Natto family from Noto Sans Mono and BIZ UD Gothic."""

import math
import os
import shutil
import tempfile
import tomllib
from copy import deepcopy
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.otlLib.builder import buildStatTable
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._g_l_y_f import Glyph
from fontTools.varLib.instancer import instantiateVariableFont
from ttfautohint import run as run_ttfautohint

from common.fetch import ensure_inputs
from common.font import (
    add_nerd_icons,
    add_substitution_feature,
    advance,
    centered,
    decompose_nested_components,
    font_revision,
    normalize_overlap,
    space_marker,
)
from common.paths import CONFIG, DIST, INPUT, LICENSE, LICENSES

FAMILY = "Natto"
FILE_PREFIX = "Natto"
STYLES = {"Regular": 400, "Bold": 700}


def version(cfg=None):
    """Return and validate the Natto release version from config.toml."""
    cfg = cfg or tomllib.loads(CONFIG.read_text())
    value = cfg["natto"]["version"]
    font_revision(value)
    return value


def weights(cfg):
    result = {}
    for style in STYLES:
        key = f"{style.lower()}_weight"
        value = cfg["natto"].get(key)
        if type(value) is not int or not 100 <= value <= 900:
            raise ValueError(f"natto.{key} must be an integer from 100 to 900")
        result[style] = value
    return result


def set_names(font, style, notices, release_version):
    names = newTable("name")
    names.names = []
    terms = "\n\n".join(
        "\n".join(line.rstrip() for line in path.read_text().splitlines())
        for path in (LICENSES / "BIZ-OFL.txt", LICENSES / "NotoSansMono-OFL.txt")
    )
    values = {
        0: "\n".join(notices),
        1: FAMILY,
        2: style,
        3: f"{release_version};{FILE_PREFIX}-{style}",
        4: f"{FAMILY} {style}",
        5: f"Version {font_revision(release_version):.4f}",
        6: f"{FILE_PREFIX}-{style}",
        13: terms,
        14: "https://openfontlicense.org/",
        16: FAMILY,
        17: style,
    }
    for key, value in values.items():
        names.setName(value, key, 3, 1, 0x409)
    font["name"] = names
    font["head"].fontRevision = font_revision(release_version)


def add_stat(font, style):
    weight = STYLES[style]
    weight_value = {"value": weight, "name": "Regular" if weight == 400 else "Bold"}
    if weight == 400:
        weight_value["flags"] = 0x2
    buildStatTable(
        font,
        [{"tag": "wght", "name": "Weight", "ordering": 0, "values": [weight_value]}],
        elidedFallbackName="Regular",
        macNames=False,
    )


def build_face(style, dest, weight, release_version, visible_space, nerd_icons):
    with TTFont(INPUT / "NotoSansMono-VF.ttf", recalcTimestamp=False) as source:
        font = instantiateVariableFont(source, {"wght": weight, "wdth": 100}, inplace=False)

    cmap = dict(font.getBestCmap())
    half = font["hmtx"][cmap[32]][0]
    em = font["head"].unitsPerEm
    glyf = font["glyf"]
    metrics = font["hmtx"].metrics
    notices = {font["name"].getDebugName(0)}
    uvs = []
    for table in font["cmap"].tables:
        if table.format == 14:
            for selector, entries in table.uvsDict.items():
                uvs.extend((cp, selector, name) for cp, name in entries)

    cfg = tomllib.loads(CONFIG.read_text())["japanese"]
    scale, shift = cfg["scale"], cfg["baseline_shift"]

    with TTFont(INPUT / f"BIZUDGothic-{style}.ttf", recalcTimestamp=False) as donor:
        notices.add(donor["name"].getDebugName(0))
        src_em = donor["head"].unitsPerEm
        donor_scale = scale * em / src_em
        local = {}

        def add(name, width):
            key = (name, width)
            if key not in local:
                new_name = f"jp{len(glyf):05d}"
                glyph, lsb = centered(donor, name, donor_scale, shift, width)
                glyf[new_name] = glyph
                metrics[new_name] = (width, lsb)
                local[key] = new_name
            return local[key]

        for cp, name in sorted(donor.getBestCmap().items()):
            if cp == 0x3000 or cp in cmap:
                continue
            width = advance(cp, donor["hmtx"][name][0], em, half)
            cmap[cp] = add(name, width)

    decompose_nested_components(glyf)
    if nerd_icons:
        notices.add(add_nerd_icons(font, cmap, half))

    marker = "ideographicSpaceMarker"
    glyf[marker], bearing = space_marker(half, em, STYLES[style] == 700)
    glyf[marker].recalcBounds(glyf)
    metrics[marker] = (2 * half, bearing)
    blank = "ideographicSpaceBlank"
    glyf[blank] = Glyph()
    metrics[blank] = (2 * half, 0)
    cmap[0x3000] = marker if visible_space else blank
    add_substitution_feature(font, "ss20", cmap[0x3000], blank if visible_space else marker)
    font.setGlyphOrder(list(glyf.glyphOrder))

    FontBuilder(font=font).setupCharacterMap(cmap, uvs=uvs, allowFallback=False)
    os2 = font["OS/2"]
    os2.recalcUnicodeRanges(font)
    os2.recalcCodePageRanges(font)
    os2.usWeightClass = STYLES[style]
    if style == "Bold":
        os2.fsSelection = (os2.fsSelection | 0x20) & ~0x40
        font["head"].macStyle |= 1
    else:
        os2.fsSelection = (os2.fsSelection | 0x40) & ~0x20
        font["head"].macStyle &= ~1
    for name in glyf.glyphOrder:
        glyph = glyf[name]
        normalize_overlap(glyph)
        if glyph.numberOfContours:
            os2.usWinAscent = max(os2.usWinAscent, glyph.yMax)
            os2.usWinDescent = max(os2.usWinDescent, -glyph.yMin)

    set_names(font, style, sorted(notice for notice in notices if notice), release_version)
    add_stat(font, style)
    for tag in ("DSIG", "fvar", "gvar", "avar", "HVAR", "MVAR", "VVAR"):
        if tag in font:
            del font[tag]
    font["maxp"].recalc(font)
    font.save(dest)


def hint_latin(path):
    """Autohint Noto's glyphs, leaving the BIZ and Nerd glyphs unhinted."""
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        auto_path = Path(tmp) / "auto.ttf"
        run_ttfautohint(
            ["--no-info", str(path), str(auto_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        with (
            TTFont(auto_path, recalcTimestamp=False) as auto,
            TTFont(path, recalcTimestamp=False) as font,
        ):
            font["maxp"] = auto["maxp"]
            font["head"].flags = auto["head"].flags | (1 << 3)
            for tag in ("fpgm", "prep", "cvt ", "gasp"):
                if tag in auto:
                    font[tag] = auto[tag]
            for name in font.getGlyphOrder():
                if name.startswith(("jp", "nerd")):
                    continue
                glyph = font["glyf"][name]
                source = auto["glyf"][name]
                if glyph.numberOfContours > 0 and source.numberOfContours > 0:
                    glyph.program = deepcopy(source.program)
            hinted = Path(tmp) / "hinted.ttf"
            font.save(hinted)
        hinted.replace(path)


def copy_licenses():
    shutil.copyfile(LICENSE, DIST / LICENSE.name)
    for path in LICENSES.iterdir():
        if path.is_dir():
            shutil.copytree(path, DIST / path.name, dirs_exist_ok=True)
        else:
            shutil.copyfile(path, DIST / path.name)


def main():
    ensure_inputs()
    cfg = tomllib.loads(CONFIG.read_text())
    japanese, glyphs, natto = cfg["japanese"], cfg["glyphs"], cfg["natto"]
    scale, shift = japanese["scale"], japanese["baseline_shift"]
    if (
        not math.isfinite(scale)
        or not 0 < scale <= 2
        or type(shift) is not int
        or abs(shift) > 2048
    ):
        raise ValueError(
            "Expected 0 < japanese.scale <= 2 and an integer japanese.baseline_shift within ±2048"
        )
    visible = glyphs.get("visible_fullwidth_space", False)
    if type(visible) is not bool:
        raise ValueError("glyphs.visible_fullwidth_space must be true or false")
    nerd = glyphs.get("nerd_icons", False)
    if type(nerd) is not bool:
        raise ValueError("glyphs.nerd_icons must be true or false")
    face_weights = weights(cfg)
    release_version = natto["version"]
    font_revision(release_version)

    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DIST) as tmp:
        paths = []
        for style in STYLES:
            path = Path(tmp) / f"{FILE_PREFIX}-{style}.ttf"
            build_face(style, path, face_weights[style], release_version, visible, nerd)
            paths.append(path)

        ascent = descent = 0
        for path in paths:
            with TTFont(path) as font:
                ascent = max(ascent, font["OS/2"].usWinAscent)
                descent = max(descent, font["OS/2"].usWinDescent)
        for path in paths:
            with TTFont(path, recalcTimestamp=False) as font:
                font["OS/2"].usWinAscent = ascent
                font["OS/2"].usWinDescent = descent
                font.save(path.with_suffix(".tmp"))
            path.with_suffix(".tmp").replace(path)
        for path in paths:
            hint_latin(path)
        for path in paths:
            os.replace(path, DIST / path.name)

    copy_licenses()
    for style in STYLES:
        print(DIST / f"{FILE_PREFIX}-{style}.ttf")


if __name__ == "__main__":
    main()
