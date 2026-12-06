"""Build the Natto family from Noto Sans Mono and Noto Sans JP."""

import math
import os
import shutil
import tempfile
import tomllib
from copy import deepcopy
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.roundTools import otRound
from fontTools.otlLib.builder import buildStatTable
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.varLib.instancer import instantiateVariableFont
from ttfautohint import run as run_ttfautohint

from common.fetch import ensure_inputs
from common.font import (
    add_nerd_icons,
    add_spacing_ligatures,
    add_substitution_feature,
    add_texture_healing,
    advance,
    centered,
    decompose_nested_components,
    font_revision,
    make_glyph,
    normalize_overlap,
    refresh_composites,
    space_marker,
)
from common.paths import CONFIG, DIST, INPUT, LICENSE, LICENSES

FAMILY = "Natto"
FILE_PREFIX = "Natto"
STYLES = {"Regular": 400, "Bold": 700, "Italic": 400, "BoldItalic": 700}
STYLE_LABELS = {
    "Regular": "Regular",
    "Bold": "Bold",
    "Italic": "Italic",
    "BoldItalic": "Bold Italic",
}
ITALIC_STYLES = {"Italic", "BoldItalic"}
# Noto Sans Mono draws the Latin; the italic styles shear the same outlines.
LATIN_VF = "NotoSansMono-VF.ttf"
# Noto Sans JP draws every non-Latin glyph.
JAPANESE_VF = "NotoSansJP-VF.ttf"
# 0xProto and Consolas centre their operator glyphs on one vertical axis so
# ligatures such as -> and := line up. Noto Sans Mono keeps text-font vertical
# positions, so the symbols used by the ligature set are re-centred first.
OPERATOR_AXIS_RATIO = 0.555  # of the x-height, matching 0xProto
OPERATOR_GLYPHS = "=-+<>/\\*"
# Noto Sans Mono's f crossbar sits at the x-height; lower it a little so the
# glyph reads like the f in Iosevka and other programming fonts.
F_CROSSBAR_DROP = 60
# Point indices of the crossbar in Noto Sans Mono's single-contour f.
F_CROSSBAR_POINTS = (1, 2, 3, 4, 20, 21, 22, 23)


def version(cfg=None):
    """Return and validate the Natto release version from config.toml."""
    cfg = cfg or tomllib.loads(CONFIG.read_text())
    value = cfg["natto"]["version"]
    font_revision(value)
    return value


def weights(cfg):
    """Return the Noto weight for each style; italic styles share the upright weights."""
    natto = cfg["natto"]
    result = {}
    for style, key in (
        ("Regular", "regular_weight"),
        ("Bold", "bold_weight"),
        ("Italic", "regular_weight"),
        ("BoldItalic", "bold_weight"),
    ):
        value = natto.get(key)
        if type(value) is not int or not 100 <= value <= 900:
            raise ValueError(f"natto.{key} must be an integer from 100 to 900")
        result[style] = value
    return result


def japanese_config(cfg):
    """Return the Japanese donor settings from config.toml."""
    japanese = cfg["japanese"]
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
    regular_weight, bold_weight = japanese["regular_weight"], japanese["bold_weight"]
    if any(
        type(value) is not int or not 100 <= value <= 900 for value in (regular_weight, bold_weight)
    ):
        raise ValueError("japanese weights must be integers from 100 to 900")
    return scale, shift, regular_weight, bold_weight


def italic_degrees(cfg):
    """Return the shear angle in degrees shared by the italic styles."""
    value = cfg["natto"].get("italic_degrees", 10)
    if type(value) not in (int, float) or not 0 <= value <= 15:
        raise ValueError("natto.italic_degrees must be between 0 and 15")
    return value


def center_operators(font, cmap):
    """Centre the ligature operator glyphs on a shared vertical axis."""
    glyf = font["glyf"]
    metrics = font["hmtx"].metrics
    axis = otRound(glyf[cmap[ord("x")]].yMax * OPERATOR_AXIS_RATIO)
    roots = set()
    for char in OPERATOR_GLYPHS:
        name = cmap[ord(char)]
        glyph = glyf[name]
        glyph.recalcBounds(glyf)
        middle = (glyph.yMin + glyph.yMax) / 2
        change = otRound(axis - middle)
        if not change:
            continue
        if glyph.numberOfContours > 0:
            glyph.coordinates = GlyphCoordinates((x, y + change) for x, y in glyph.coordinates)
            glyph.recalcBounds(glyf)
        else:
            for component in glyph.components:
                component.y += change
            glyph.recalcBounds(glyf)
        metrics[name] = (metrics[name][0], glyph.xMin)
        roots.add(name)
    refresh_composites(font, roots)


def lower_f_crossbar(font, cmap):
    """Lower the f crossbar by F_CROSSBAR_DROP units."""
    glyf = font["glyf"]
    name = cmap[ord("f")]
    glyph = glyf[name]
    if glyph.numberOfContours != 1 or len(glyph.coordinates) != 25:
        raise ValueError("unexpected f outline: expected Noto Sans Mono's f")
    for index in F_CROSSBAR_POINTS:
        x, y = glyph.coordinates[index]
        glyph.coordinates[index] = (x, y - F_CROSSBAR_DROP)
    glyph.recalcBounds(glyf)
    font["hmtx"][name] = (font["hmtx"][name][0], glyph.xMin)
    refresh_composites(font, {name})


def japanese_donors(style, regular_weight, bold_weight):
    """Return (path, variable-weight) pairs for the Japanese glyphs."""
    weight = regular_weight if STYLES[style] == 400 else bold_weight
    return [(INPUT / JAPANESE_VF, weight)]


def shear_latin(font, half, slant):
    """Shear every Latin glyph for the italic styles.

    Composite outlines are flattened first so accents lean with their base.
    """
    glyf = font["glyf"]
    metrics = font["hmtx"].metrics
    outlines = {}
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if glyph.numberOfContours == 0:
            continue
        points, ends, flags = glyph.getCoordinates(glyf)
        if ends:
            outlines[name] = (points, ends, flags)
    margin = otRound(half * 0.01)
    for name, (points, ends, flags) in outlines.items():
        advance = metrics[name][0]
        ys = [y for _, y in points]
        middle = (min(ys) + max(ys)) / 2
        sheared = [(x + slant * (y - middle), y) for x, y in points]
        if advance:
            # Center the sheared ink in the fixed advance; squeeze only the
            # few wide glyphs that would otherwise overflow their cell.
            xs = [x for x, _ in sheared]
            left, right = min(xs), max(xs)
            ink = right - left
            fit = min(1.0, (half - 2 * margin) / ink) if ink else 1.0
            if fit < 1:
                centre = (left + right) / 2
                sheared = [(centre + (x - centre) * fit, y) for x, y in sheared]
                left = min(x for x, _ in sheared)
                right = max(x for x, _ in sheared)
            shift = (half - left - right) / 2
            sheared = [(x + shift, y) for x, y in sheared]
        glyph = make_glyph(((otRound(x), otRound(y)) for x, y in sheared), ends, flags)
        glyph.recalcBounds(glyf)
        glyf[name] = glyph
        metrics[name] = (advance, glyph.xMin)


def fit_japanese(donor, name, scale, shift, width, slant):
    """Center a Japanese glyph in the cell and slant it for the italic styles."""
    glyph, lsb = centered(donor, name, scale, shift, width)
    if slant and glyph.numberOfContours:
        # Pivot about the vertical middle of the ink and keep the sheared
        # outline inside the cell.
        mid = (glyph.yMin + glyph.yMax) / 2
        points = [(x + slant * (y - mid), y) for x, y in glyph.coordinates]
        left = min(x for x, _ in points)
        right = max(x for x, _ in points)
        fit = min(1, width / max(1, right - left)) if width else 1
        offset = min(max(0, -left * fit), width - right * fit) if width else 0
        glyph.coordinates = GlyphCoordinates((otRound(x * fit + offset), y) for x, y in points)
        glyph.recalcBounds(donor["glyf"])
        lsb = glyph.xMin
    return glyph, lsb


def set_italic_metrics(font, degrees):
    """Set the italic angle and caret slope for a sheared face."""
    font["post"].italicAngle = -degrees
    font["hhea"].caretSlopeRise = 1000
    font["hhea"].caretSlopeRun = otRound(1000 * math.tan(math.radians(degrees)))


def set_names(font, style, notices, release_version):
    names = newTable("name")
    names.names = []
    terms = "\n\n".join(
        "\n".join(line.rstrip() for line in path.read_text().splitlines())
        for path in (
            LICENSES / "NotoSansJP-OFL.txt",
            LICENSES / "NotoSansMono-OFL.txt",
        )
    )
    label = STYLE_LABELS[style]
    values = {
        0: "\n".join(notices),
        1: FAMILY,
        2: label,
        3: f"{release_version};{FILE_PREFIX}-{style}",
        4: f"{FAMILY} {label}",
        5: f"Version {font_revision(release_version):.4f}",
        6: f"{FILE_PREFIX}-{style}",
        13: terms,
        14: "https://openfontlicense.org/",
        16: FAMILY,
        17: label,
    }
    for key, value in values.items():
        names.setName(value, key, 3, 1, 0x409)
    font["name"] = names
    font["head"].fontRevision = font_revision(release_version)


def add_stat(font, style):
    """Describe weight and italic relationships in a STAT table."""
    weight = STYLES[style]
    weight_value = {"value": weight, "name": "Regular" if weight == 400 else "Bold"}
    if weight == 400:
        weight_value["flags"] = 0x2  # ELIDABLE_AXIS_VALUE_NAME
    if style in ITALIC_STYLES:
        ital_value = {"value": 1, "name": "Italic"}
    else:
        # Roman links to the italic value, as the naming spec expects for statics.
        ital_value = {"value": 0, "name": "Roman", "flags": 0x2, "linkedValue": 1.0}
    buildStatTable(
        font,
        [
            {"tag": "wght", "name": "Weight", "ordering": 0, "values": [weight_value]},
            {"tag": "ital", "name": "Italic", "ordering": 1, "values": [ital_value]},
        ],
        elidedFallbackName="Regular",
        macNames=False,
    )


def build_face(
    style,
    dest,
    weight,
    release_version,
    visible_space,
    nerd_icons,
    *,
    jp_scale,
    jp_shift,
    jp_regular_weight,
    jp_bold_weight,
    slant_degrees,
):
    with TTFont(INPUT / LATIN_VF, recalcTimestamp=False) as source:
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

    center_operators(font, cmap)
    lower_f_crossbar(font, cmap)
    italic = style in ITALIC_STYLES
    slant = math.tan(math.radians(slant_degrees)) if italic else 0
    if italic:
        shear_latin(font, half, slant)
        set_italic_metrics(font, slant_degrees)
    add_spacing_ligatures(font, cmap)
    add_texture_healing(font)

    for path, weight in japanese_donors(style, jp_regular_weight, jp_bold_weight):
        with TTFont(path, recalcTimestamp=False) as donor_source:
            donor = (
                instantiateVariableFont(donor_source, {"wght": weight}, inplace=False)
                if weight
                else donor_source
            )
            notice = donor["name"].getDebugName(0)
            if notice:
                notices.add(notice)
            src_em = donor["head"].unitsPerEm
            donor_scale = jp_scale * em / src_em
            local = {}

            def add(name, width, local=local, donor=donor, donor_scale=donor_scale):
                key = (name, width)
                if key not in local:
                    new_name = f"jp{len(glyf):05d}"
                    glyph, lsb = fit_japanese(donor, name, donor_scale, jp_shift, width, slant)
                    glyf[new_name] = glyph
                    metrics[new_name] = (width, lsb)
                    local[key] = new_name
                return local[key]

            for cp, name in sorted(donor.getBestCmap().items()):
                if cp == 0x3000 or cp in cmap:
                    continue
                width = advance(cp, donor["hmtx"][name][0], src_em, half)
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
    bold = STYLES[style] == 700
    fs_selection = os2.fsSelection & ~(0x01 | 0x20 | 0x40)
    if bold:
        fs_selection |= 0x20
    elif not italic:
        fs_selection |= 0x40
    if italic:
        fs_selection |= 0x01
    os2.fsSelection = fs_selection
    if bold:
        font["head"].macStyle |= 1
    else:
        font["head"].macStyle &= ~1
    if italic:
        font["head"].macStyle |= 1 << 1
    else:
        font["head"].macStyle &= ~(1 << 1)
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
    """Autohint the Latin glyphs, leaving the Japanese and Nerd glyphs unhinted.

    Generated ligature and Texture Healing glyphs must be hinted as well;
    otherwise they do not snap to the same blue zones as the text around them.
    """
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
    glyphs, natto = cfg["glyphs"], cfg["natto"]
    jp_scale, jp_shift, jp_regular_weight, jp_bold_weight = japanese_config(cfg)
    slant_degrees = italic_degrees(cfg)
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
            build_face(
                style,
                path,
                face_weights[style],
                release_version,
                visible,
                nerd,
                jp_scale=jp_scale,
                jp_shift=jp_shift,
                jp_regular_weight=jp_regular_weight,
                jp_bold_weight=jp_bold_weight,
                slant_degrees=slant_degrees,
            )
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
