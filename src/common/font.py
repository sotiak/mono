"""Reusable TrueType helpers shared by the Sotiak and Natto builds."""

import re
import unicodedata

from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Identity
from fontTools.otlLib.builder import buildLookup, buildSingleSubstSubtable
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program

from .paths import INPUT


def font_revision(version):
    if not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]?)\.(0|[1-9][0-9]?)", version):
        raise ValueError("Version must be MAJOR.MINOR.PATCH with minor and patch in 0..99")
    major, minor, patch = map(int, version.split("."))
    if major > 32767:
        raise ValueError("Version major must be in 0..32767 for head.fontRevision")
    # Four decimal places keep each release distinct after 16.16 fixed-point rounding.
    return major + minor / 100 + patch / 10000


def advance(cp, original, em, half):
    ch = chr(cp)
    if not original or unicodedata.category(ch) in {"Mn", "Me", "Cf"}:
        return 0
    width = unicodedata.east_asian_width(ch)
    if width in {"W", "F"}:
        return 2 * half
    if width in {"H", "Na"}:
        return half
    return 2 * half if original > em / 2 else half


def make_glyph(points, ends, flags):
    """Build an unhinted simple glyph; ttfautohint restores hints afterwards."""
    glyph = Glyph()
    glyph.numberOfContours = len(ends)
    glyph.coordinates = GlyphCoordinates(points)
    glyph.endPtsOfContours = list(ends)
    glyph.flags = bytearray(flags)
    glyph.program = Program()
    glyph.program.fromBytecode(b"")
    return glyph


def centered(src, name, scale, shift, width):
    # Flatten components before the transform so IDs and hint programs do not
    # refer back to the donor font. Center the source advance box (punctuation
    # intentionally has asymmetric ink and bearings).
    table = src["glyf"]
    points, ends, flags = table[name].getCoordinates(table)
    if not ends:
        return Glyph(), 0
    old_width = src["hmtx"][name][0]
    offset = (width - old_width * scale) / 2
    glyph = make_glyph(
        ((otRound(x * scale + offset), otRound(y * scale + shift)) for x, y in points),
        ends,
        flags,
    )
    glyph.recalcBounds(table)
    return glyph, glyph.xMin


def normalize_overlap(glyph):
    """Keep the overlap hint on the first point, the only place OTS allows it."""
    if glyph.numberOfContours > 0 and glyph.flags and any(flag & 0x40 for flag in glyph.flags):
        glyph.flags = bytearray(
            (flag & ~0x40) | (0x40 if index == 0 else 0) for index, flag in enumerate(glyph.flags)
        )


def refresh_composites(font, roots):
    """Recalculate composite bounds that depend on replaced base glyphs."""
    affected = set(roots)
    changed = True
    while changed:
        changed = False
        for name in font.getGlyphOrder():
            glyph = font["glyf"][name]
            if (
                glyph.numberOfContours < 0
                and name not in affected
                and any(component.glyphName in affected for component in glyph.components)
            ):
                affected.add(name)
                changed = True
    for name in font.getGlyphOrder():
        glyph = font["glyf"][name]
        if name in affected and glyph.numberOfContours < 0:
            glyph.recalcBounds(font["glyf"])


def add_nerd_icons(font, cmap, half):
    """Fit the symbols-only donor's PUA outlines in a single cell."""
    with TTFont(INPUT / "NerdSymbols.ttf") as donor:
        for cp, name in sorted(donor.getBestCmap().items()):
            if cp in cmap or unicodedata.category(chr(cp)) != "Co":
                continue
            source = donor["glyf"][name]
            if not source.numberOfContours:
                continue
            # Cached bounds can differ by a unit between otherwise identical
            # upstream builds; use the outline itself for scaling.
            source.recalcBounds(donor["glyf"])
            width = max(1, source.xMax - source.xMin)
            height = max(1, source.yMax - source.yMin)
            ascent, descent = font["hhea"].ascent, font["hhea"].descent
            scale = min(
                font["head"].unitsPerEm / donor["head"].unitsPerEm,
                half / width,
                (ascent - descent) / height,
            )
            shift = (ascent + descent - scale * (source.yMax + source.yMin)) / 2
            glyph, _ = centered(donor, name, scale, shift, half)
            dx = otRound((half - glyph.xMax - glyph.xMin) / 2)
            glyph.coordinates.translate((dx, 0))
            glyph.recalcBounds(font["glyf"])
            target = f"nerd{cp:X}"
            font["glyf"][target] = glyph
            font["hmtx"][target] = (half, glyph.xMin)
            cmap[cp] = target
        return donor["name"].getDebugName(0)


def flatten_glyph(name, glyf, pen, transform=Identity):
    """Draw a glyph into pen with its component references resolved."""
    glyph = glyf[name]
    if glyph.isComposite():
        for component in glyph.components:
            component_name, component_transform = component.getComponentInfo()
            flatten_glyph(component_name, glyf, pen, transform.transform(component_transform))
    else:
        glyph.draw(TransformPen(pen, transform), glyf)


def decompose_nested_components(glyf):
    """Flatten composites that point at other composites, which some renderers mishandle."""
    # glyf iterates integer keys, so spell out .keys() for the glyph names.
    composites = {name for name in glyf.keys() if glyf[name].isComposite()}  # noqa: SIM118
    for name in list(glyf.keys()):
        glyph = glyf[name]
        if glyph.isComposite() and any(c.glyphName in composites for c in glyph.components):
            pen = TTGlyphPen(None)
            flatten_glyph(name, glyf, pen)
            glyf[name] = pen.glyph()
            glyf[name].recalcBounds(glyf)


def sanitize_glyph_name(name):
    """Return a PostScript-safe name as recommended by Microsoft's OpenType spec."""
    if name in {".notdef", ".null"} or name.startswith(".ttfautohint"):
        return name
    if name == "nonbreakingspace":
        return "uni00A0"
    name = name.lstrip(".").replace("-", "_")
    if not (name[0].isascii() and (name[0].isalpha() or name[0] == "_")):
        name = f"g{name}"
    return name


def set_glyph_names(font):
    """Rename glyphs in the post table so PDF and PostScript accept them."""
    post = font["post"]
    seen = set()
    for name in font.getGlyphOrder():
        safe = sanitize_glyph_name(name)
        if safe in seen:
            raise ValueError(f"Glyph name collision: {name} -> {safe}")
        seen.add(safe)
        if safe != name:
            post.mapping[name] = safe


def space_marker(half, em, bold):
    pen = TTGlyphPen(None)
    center_y = otRound(em * 0.35)
    radius = otRound(em * 0.36)
    leg = otRound(em * 0.135)
    stroke = otRound(em * (0.060 if bold else 0.046))
    dash = otRound(em * 0.085)
    # Draw one rounded corner and the middle dash, rotating both to each edge.
    for quadrant in range(4):

        def point(x, y, rotation=quadrant):
            for _ in range(rotation):
                x, y = -y, x
            return half + x, center_y + y

        r = radius
        pen.moveTo(point(r - leg, r))
        pen.qCurveTo(point(r, r), point(r, r - leg))
        pen.lineTo(point(r - stroke, r - leg))
        pen.qCurveTo(point(r - stroke, r - stroke), point(r - leg, r - stroke))
        pen.closePath()
        pen.moveTo(point(-dash, r))
        pen.lineTo(point(dash, r))
        pen.lineTo(point(dash, r - stroke))
        pen.lineTo(point(-dash, r - stroke))
        pen.closePath()
    return pen.glyph(), half - radius


def add_feature(font, tag, lookup_indices):
    table = font["GSUB"].table
    feature = otTables.FeatureRecord()
    feature.FeatureTag = tag
    feature.Feature = otTables.Feature()
    feature.Feature.FeatureParams = None
    feature.Feature.LookupListIndex = list(lookup_indices)
    feature.Feature.LookupCount = len(lookup_indices)
    features = table.FeatureList
    index = len(features.FeatureRecord)
    features.FeatureRecord.append(feature)
    features.FeatureCount = index + 1
    for record in table.ScriptList.ScriptRecord:
        script = record.Script
        languages = [r.LangSys for r in script.LangSysRecord]
        if script.DefaultLangSys:
            languages.append(script.DefaultLangSys)
        for lang in languages:
            lang.FeatureIndex.append(index)
            lang.FeatureCount = len(lang.FeatureIndex)


def add_substitution_feature(font, tag, original, alternate):
    lookups = font["GSUB"].table.LookupList
    lookups.Lookup.append(buildLookup([buildSingleSubstSubtable({original: alternate})]))
    lookups.LookupCount = len(lookups.Lookup)
    add_feature(font, tag, [lookups.LookupCount - 1])
