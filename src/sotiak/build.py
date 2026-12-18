"""Build the Sotiak Mono family from Recursive Mono Linear and M PLUS 3."""

import math
import os
import tempfile
import tomllib
from pathlib import Path

from fontTools.designspaceLib import AxisDescriptor, DesignSpaceDocument, SourceDescriptor
from fontTools.fontBuilder import FontBuilder
from fontTools.otlLib.builder import buildStatTable
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._g_l_y_f import Glyph
from fontTools.varLib import build as varLib_build
from fontTools.varLib.instancer import instantiateVariableFont

from common.fetch import ensure_inputs
from common.font import (
    add_nerd_icons,
    add_substitution_feature,
    add_texture_healing,
    advance,
    copy_licenses,
    decompose_nested_components,
    fit_japanese,
    font_revision,
    hint_latin,
    normalize_overlap,
    set_italic_metrics,
    space_marker,
)
from common.paths import CONFIG, DIST, INPUT, LICENSES, PYPROJECT

FAMILY = "Sotiak Mono"
FILE_PREFIX = "SotiakMono"
WEIGHTS = {
    "Light": 300,
    "Regular": 400,
    "Medium": 500,
    "SemiBold": 600,
    "Bold": 700,
    "ExtraBold": 800,
    "Black": 900,
}
WEIGHT_NAMES = {weight: name for name, weight in WEIGHTS.items()}
STYLES = dict(WEIGHTS)
STYLES.update(
    ("Italic" if name == "Regular" else f"{name}Italic", weight) for name, weight in WEIGHTS.items()
)
STYLE_LABELS = {name: name for name in WEIGHTS}
STYLE_LABELS.update(
    (
        "Italic" if name == "Regular" else f"{name}Italic",
        "Italic" if name == "Regular" else f"{name} Italic",
    )
    for name in WEIGHTS
)
ITALIC_STYLES = set(STYLES) - set(WEIGHTS)
VARIABLE_FILES = {
    False: f"{FILE_PREFIX}[wght].ttf",
    True: f"{FILE_PREFIX}-Italic[wght].ttf",
}
LATIN_VF = "Recursive-VF.ttf"
JAPANESE_VF = "MPLUS3-VF.ttf"
# M PLUS 3 is drawn at 1.12 so that its 1000-unit em reads just under Recursive's
# 1200-unit fullwidth cell. These weights put its stems on Recursive's stems.
JAPANESE_WEIGHTS = {
    "Light": 260,
    "Regular": 405,
    "Medium": 455,
    "SemiBold": 500,
    "Bold": 600,
    "ExtraBold": 700,
    "Black": 800,
}
# Recursive's rvrn swaps i/l for their .mono forms at MONO=1, so those are
# the glyphs Texture Healing must target.
TEXTURE_SHRINK = ("i.mono", "l.mono", "t")
TEXTURE_EXPAND = ("m",)
ITALIC_TEXTURE_SHRINK = ("i.italic", "l.italic", "t")
ITALIC_TEXTURE_EXPAND = ("m.italic",)
# Recursive varies these by weight; a family needs one shared value.
UNDERLINE_POSITION = -193
UNDERLINE_THICKNESS = 72
STRIKEOUT_POSITION = 301
STRIKEOUT_SIZE = 72


def project_version():
    """Return the release version advertised by the generated fonts."""
    value = tomllib.loads(PYPROJECT.read_text())["project"]["version"]
    font_revision(value)
    return value


def japanese_config(cfg):
    """Return the Japanese donor settings from config.toml."""
    japanese = cfg["sotiak"]["japanese"]
    scale, shift = japanese["scale"], japanese["baseline_shift"]
    if (
        not math.isfinite(scale)
        or not 0 < scale <= 2
        or type(shift) is not int
        or abs(shift) > 2048
    ):
        raise ValueError(
            "Expected 0 < sotiak.japanese.scale <= 2 and an integer "
            "sotiak.japanese.baseline_shift within ±2048"
        )
    return scale, shift


def italic_degrees(cfg):
    """Return the slant angle shared by Recursive and the Japanese."""
    value = cfg["sotiak"].get("italic_degrees", 9)
    if type(value) not in (int, float) or not 0 <= value <= 20:
        raise ValueError("sotiak.italic_degrees must be between 0 and 20")
    return value


def latin_coordinates(style, slant_degrees):
    """Return the Recursive axis values that make the style."""
    italic = style in ITALIC_STYLES
    return {
        "MONO": 1.0,
        "CASL": 0.0,
        "wght": float(STYLES[style]),
        "slnt": -float(slant_degrees) if italic else 0.0,
        "CRSV": 1.0 if italic else 0.5,
    }


def japanese_weight(style):
    """Return the Noto weight that matches the style's Recursive stem."""
    return JAPANESE_WEIGHTS[WEIGHT_NAMES[STYLES[style]]]


def style_for_weight(weight_name, italic):
    """Return the static style key for a weight name in a roman or italic family."""
    if not italic:
        return weight_name
    return "Italic" if weight_name == "Regular" else f"{weight_name}Italic"


def texture_bases(style):
    """Return the glyphs rvrn actually reaches in this style."""
    if style in ITALIC_STYLES:
        return ITALIC_TEXTURE_SHRINK, ITALIC_TEXTURE_EXPAND
    return TEXTURE_SHRINK, TEXTURE_EXPAND


def legacy_family(style):
    """Return the name ID 1 family, kept RIBBI-compatible for Regular and Bold."""
    if STYLES[style] in (400, 700):
        return FAMILY
    return f"{FAMILY} {STYLE_LABELS[style].removesuffix(' Italic')}"


def legacy_style(style):
    """Return the name ID 2 subfamily, limited to the four RIBBI names."""
    if style in ITALIC_STYLES:
        return "Bold Italic" if STYLES[style] == 700 else "Italic"
    return "Bold" if STYLES[style] == 700 else "Regular"


def license_terms():
    """Return the embedded OFL notices for Recursive and M PLUS 3."""
    return "\n\n".join(
        "\n".join(line.rstrip() for line in path.read_text().splitlines())
        for path in (
            LICENSES / "Recursive-OFL.txt",
            LICENSES / "MPlus3-OFL.txt",
        )
    )


def set_names(font, style, notices, release_version):
    names = newTable("name")
    names.names = []
    label = STYLE_LABELS[style]
    values = {
        0: "\n".join(notices),
        1: legacy_family(style),
        2: legacy_style(style),
        3: f"{release_version};{FILE_PREFIX}-{style}",
        4: f"{FAMILY} {label}",
        5: f"Version {font_revision(release_version):.4f}",
        6: f"{FILE_PREFIX}-{style}",
        13: license_terms(),
        14: "https://openfontlicense.org/",
        16: FAMILY,
        17: label,
    }
    for key, value in values.items():
        names.setName(value, key, 3, 1, 0x409)
    font["name"] = names
    font["head"].fontRevision = font_revision(release_version)


def set_variable_names(font, italic, notices, release_version):
    """Write the shared family name entries of a variable font."""
    names = newTable("name")
    names.names = []
    style = "Italic" if italic else "Regular"
    values = {
        0: "\n".join(notices),
        1: FAMILY,
        2: style,
        3: f"{release_version};{FILE_PREFIX}-{style}",
        4: f"{FAMILY} {style}",
        5: f"Version {font_revision(release_version):.4f}",
        6: f"{FILE_PREFIX}-{style}",
        13: license_terms(),
        14: "https://openfontlicense.org/",
        16: FAMILY,
        17: style,
    }
    for key, value in values.items():
        names.setName(value, key, 3, 1, 0x409)
    font["name"] = names
    font["head"].fontRevision = font_revision(release_version)


def add_stat(font, style):
    """Describe weight and italic relationships in a STAT table."""
    weight = STYLES[style]
    weight_value = {"value": weight, "name": WEIGHT_NAMES[weight]}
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


def add_variable_stat(font, italic):
    """Describe the full weight range and italic relationship in a STAT table."""
    weight_values = []
    for weight_name, weight in WEIGHTS.items():
        value = {"value": weight, "name": weight_name}
        if weight == 400:
            value["flags"] = 0x2  # ELIDABLE_AXIS_VALUE_NAME
        weight_values.append(value)
    if italic:
        ital_value = {"value": 1, "name": "Italic"}
    else:
        ital_value = {"value": 0, "name": "Roman", "flags": 0x2, "linkedValue": 1.0}
    buildStatTable(
        font,
        [
            {"tag": "wght", "name": "Weight", "ordering": 0, "values": weight_values},
            {"tag": "ital", "name": "Italic", "ordering": 1, "values": [ital_value]},
        ],
        elidedFallbackName="Regular",
        macNames=False,
    )


def add_variable_tables(font, italic, slant_degrees):
    """Replace the default master's style metadata with variable-font tables."""
    instance_names = {
        weight: (
            STYLE_LABELS[style_for_weight(weight_name, italic)],
            f"{FILE_PREFIX}-{style_for_weight(weight_name, italic)}",
        )
        for weight_name, weight in WEIGHTS.items()
    }
    axes = [
        (
            "wght",
            float(min(WEIGHTS.values())),
            float(WEIGHTS["Regular"]),
            float(max(WEIGHTS.values())),
            "Weight",
        )
    ]
    instances = [
        {
            "location": {"wght": float(weight)},
            "stylename": instance_names[weight][0],
            "postscriptfontname": instance_names[weight][1],
        }
        for weight in WEIGHTS.values()
    ]
    FontBuilder(font=font).setupFvar(axes, instances)
    avar = newTable("avar")
    avar.segments = {"wght": {-1.0: -1.0, 0.0: 0.0, 1.0: 1.0}}
    font["avar"] = avar
    add_variable_stat(font, italic)

    os2 = font["OS/2"]
    os2.usWeightClass = 400
    os2.xAvgCharWidth = font["hmtx"][font.getBestCmap()[32]][0]
    fs_selection = os2.fsSelection & ~(0x01 | 0x20 | 0x40)
    if italic:
        fs_selection |= 0x01
        font["head"].macStyle |= 1 << 1
        set_italic_metrics(font, slant_degrees)
    else:
        fs_selection |= 0x40
        font["head"].macStyle &= ~(1 << 1)
        font["post"].italicAngle = 0
        font["hhea"].caretSlopeRise = 1000
        font["hhea"].caretSlopeRun = 0
    os2.fsSelection = fs_selection | 0x80
    font["head"].macStyle &= ~1
    os2.panose.bFamilyType = 2
    os2.panose.bProportion = 9


def build_variable_face(italic, master_paths, dest, release_version, slant_degrees):
    """Build the upright or italic variable face from the static master files."""
    designspace = DesignSpaceDocument()
    axis = AxisDescriptor()
    axis.name = "Weight"
    axis.tag = "wght"
    axis.minimum = float(min(WEIGHTS.values()))
    axis.default = float(WEIGHTS["Regular"])
    axis.maximum = float(max(WEIGHTS.values()))
    designspace.addAxis(axis)
    for weight_name, weight in WEIGHTS.items():
        style = style_for_weight(weight_name, italic)
        source = SourceDescriptor()
        source.path = str(master_paths[style])
        source.filename = str(master_paths[style])
        source.name = style
        source.familyName = FAMILY
        source.styleName = STYLE_LABELS[style]
        source.location = {"Weight": float(weight)}
        designspace.addSource(source)

    font, _, _ = varLib_build(designspace)
    notice = font["name"].getDebugName(0)
    set_variable_names(font, italic, [notice] if notice else [], release_version)
    add_variable_tables(font, italic, slant_degrees)
    if "DSIG" in font:
        del font["DSIG"]
    font["maxp"].recalc(font)
    font.save(dest)


def build_face(
    style,
    dest,
    release_version,
    visible_space,
    nerd_icons,
    *,
    jp_scale,
    jp_shift,
    slant_degrees,
):
    with TTFont(INPUT / LATIN_VF, recalcTimestamp=False) as source:
        font = instantiateVariableFont(
            source, latin_coordinates(style, slant_degrees), inplace=False
        )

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

    italic = style in ITALIC_STYLES
    slant = math.tan(math.radians(slant_degrees)) if italic else 0
    if italic:
        set_italic_metrics(font, slant_degrees)
    # Recursive has no Texture Healing; the shaped i/l/t/m alternates are added as calt.
    shrink, expand = texture_bases(style)
    add_texture_healing(font, shrink=shrink, expand=expand)

    with TTFont(INPUT / JAPANESE_VF, recalcTimestamp=False) as donor_source:
        donor = instantiateVariableFont(
            donor_source, {"wght": japanese_weight(style)}, inplace=False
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
    # Recursive already uses ss20 for its slashed zero, so visible space is ss19.
    add_substitution_feature(font, "ss19", cmap[0x3000], blank if visible_space else marker)
    font.setGlyphOrder(list(glyf.glyphOrder))
    for name in glyf.glyphOrder:
        normalize_overlap(glyf[name])

    FontBuilder(font=font).setupCharacterMap(cmap, uvs=uvs or None, allowFallback=False)
    os2 = font["OS/2"]
    os2.recalcUnicodeRanges(font)
    os2.recalcCodePageRanges(font)
    # Windows/GDI derives CJK fullwidth advances from xAvgCharWidth; a
    # glyph-count average of mixed half/fullwidth fonts makes Japanese too wide.
    os2.xAvgCharWidth = half
    os2.usWeightClass = STYLES[style]
    # Recursive has no PANOSE data; mark the instanced family as monospaced.
    os2.panose.bFamilyType = 2
    os2.panose.bProportion = 9
    font["post"].underlinePosition = UNDERLINE_POSITION
    font["post"].underlineThickness = UNDERLINE_THICKNESS
    os2.yStrikeoutPosition = STRIKEOUT_POSITION
    os2.yStrikeoutSize = STRIKEOUT_SIZE
    bold = STYLES[style] == 700
    fs_selection = os2.fsSelection & ~(0x01 | 0x20 | 0x40)
    if bold:
        fs_selection |= 0x20
    elif not italic:
        fs_selection |= 0x40
    if italic:
        fs_selection |= 0x01
    # Cover every glyph in the legacy win metrics while asking modern
    # renderers to use the unchanged typo metrics for line spacing.
    fs_selection |= 0x80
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


def main():
    ensure_inputs()
    cfg = tomllib.loads(CONFIG.read_text())
    glyphs = cfg["glyphs"]
    jp_scale, jp_shift = japanese_config(cfg)
    slant_degrees = italic_degrees(cfg)
    visible = glyphs.get("visible_fullwidth_space", False)
    if type(visible) is not bool:
        raise ValueError("glyphs.visible_fullwidth_space must be true or false")
    nerd = glyphs.get("nerd_icons", False)
    if type(nerd) is not bool:
        raise ValueError("glyphs.nerd_icons must be true or false")
    release_version = project_version()
    font_revision(release_version)

    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DIST) as tmp:
        paths = []
        style_paths = {}
        for style in STYLES:
            path = Path(tmp) / f"{FILE_PREFIX}-{style}.ttf"
            build_face(
                style,
                path,
                release_version,
                visible,
                nerd,
                jp_scale=jp_scale,
                jp_shift=jp_shift,
                slant_degrees=slant_degrees,
            )
            paths.append(path)
            style_paths[style] = path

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

        variable_paths = []
        for italic in (False, True):
            path = Path(tmp) / VARIABLE_FILES[italic]
            masters = {}
            for weight_name in WEIGHTS:
                style = style_for_weight(weight_name, italic)
                masters[style] = style_paths[style]
            build_variable_face(italic, masters, path, release_version, slant_degrees)
            variable_paths.append(path)

        for path in paths + variable_paths:
            hint_latin(path)
        for path in paths + variable_paths:
            os.replace(path, DIST / path.name)

    copy_licenses()
    for style in STYLES:
        print(DIST / f"{FILE_PREFIX}-{style}.ttf")
    for italic in (False, True):
        print(DIST / VARIABLE_FILES[italic])


if __name__ == "__main__":
    main()
