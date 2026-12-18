"""Reusable TrueType helpers shared by the Sotiak and Natto builds."""

import math
import re
import shutil
import tempfile
import unicodedata
from copy import deepcopy
from io import BytesIO
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.misc.roundTools import otRound
from fontTools.misc.transform import Identity
from fontTools.otlLib.builder import (
    buildLookup,
    buildSingleSubstSubtable,
)
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program
from ttfautohint import run as run_ttfautohint

from .paths import DIST, INPUT, LICENSE, LICENSES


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


def shear_latin(font, half, slant):
    """Shear every Latin glyph for a synthetic italic face.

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


def set_italic_metrics(font, degrees):
    """Set the italic angle and caret slope for an italic face."""
    font["post"].italicAngle = -degrees
    font["hhea"].caretSlopeRise = 1000
    font["hhea"].caretSlopeRun = otRound(1000 * math.tan(math.radians(degrees)))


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


# Texture Healing set used here: i/l/t shrink, m expands.
TEXTURE_SHRINK = ("i", "l", "t")
TEXTURE_EXPAND = ("m",)
TEXTURE_SHRINK_AMOUNT = 0.14
TEXTURE_EXPAND_AMOUNT = 0.12
TEXTURE_HOLD = 0.3
TEXTURE_EDGE = 0.6
TEXTURE_STEM_SPAN = 0.25
TEXTURE_STEM_DRIFT = 0.05
TEXTURE_STEM_MIN_DRIFT = 3.0
TEXTURE_SPACE_GIVERS = (
    "period",
    "comma",
    "colon",
    "semicolon",
    "parenleft",
    "parenright",
    "braceleft",
    "braceright",
    "bracketleft",
    "bracketright",
    "quotesingle",
    "quotedbl",
    "grave",
    "space",
)


def texture_vertical_runs(points, ends, slant):
    """Return (vertical span, point indices) for long vertical or slanted edges."""
    height = max(y for _, y in points) - min(y for _, y in points)
    if height <= 0:
        return []
    sheared_x = [x - slant * y for x, y in points]
    runs = []
    start = 0
    for end in ends:
        count = end - start + 1
        edges = []
        for offset in range(count):
            first = start + offset
            second = start + (offset + 1) % count
            dx = sheared_x[second] - sheared_x[first]
            dy = points[second][1] - points[first][1]
            vertical = abs(dy) > 0 and abs(dx) <= max(
                TEXTURE_STEM_MIN_DRIFT, abs(dy) * TEXTURE_STEM_DRIFT
            )
            edges.append((first, second, vertical, abs(dy)))

        # Start at a non-vertical edge so a run cannot be split across the
        # contour closure.
        first_break = next((index for index, edge in enumerate(edges) if not edge[2]), 0)
        order = list(range(first_break, count)) + list(range(0, first_break))
        run = []

        def collect(edges_in_run):
            if not edges_in_run:
                return
            span = sum(edge[3] for edge in edges_in_run)
            if span < TEXTURE_STEM_SPAN * height:
                return
            indices = set()
            for first, second, _, _ in edges_in_run:
                indices.add(first)
                indices.add(second)
            runs.append((span, indices))

        for index in order:
            edge = edges[index]
            if edge[2]:
                run.append(edge)
            else:
                collect(run)
                run = []
        collect(run)
        start = end + 1

    return runs


def texture_stem_points(points, ends, slant):
    """Return the indices of points on the two longest vertical stem edges."""
    protected = set()
    runs = sorted(
        texture_vertical_runs(points, ends, slant), key=lambda item: item[0], reverse=True
    )
    for _, indices in runs[:2]:
        protected.update(indices)
    return protected


def texture_stem_edges(points, ends, slant):
    """Return the three vertical stem edge ranges in sheared x coordinates."""
    y_min = min(y for _, y in points)
    y_max = max(y for _, y in points)
    height = y_max - y_min
    if height <= 0:
        raise ValueError("texture healing: empty glyph")
    for fraction in (0.5, 0.4, 0.6, 0.3, 0.7):
        y = y_min + height * fraction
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
        if len(intersections) == 6:
            intersections.sort()
            sheared = [x - slant * y for x in intersections]
            return [(sheared[index], sheared[index + 1]) for index in range(0, 6, 2)]
    raise ValueError("texture healing: expected three vertical stems")


def texture_stem_warp(x, edges, shifts):
    """Map a sheared x coordinate through three moving m stems."""
    (_, left_inner), (middle_edge, middle_inner), (right_edge, _) = edges
    left_shift, middle_shift, right_shift = shifts
    if x <= left_inner:
        return x + left_shift
    if x < middle_edge:
        ratio = (x - left_inner) / (middle_edge - left_inner)
        return x + left_shift + (middle_shift - left_shift) * ratio
    if x <= middle_inner:
        return x + middle_shift
    if x < right_edge:
        ratio = (x - middle_inner) / (right_edge - middle_inner)
        return x + middle_shift + (right_shift - middle_shift) * ratio
    return x + right_shift


def add_texture_healing(font, shrink=TEXTURE_SHRINK, expand=TEXTURE_EXPAND):
    """Add Texture Healing alternates and calt rules.

    The design follows Monaspace's Texture Healing; the generated calt
    lookups currently use the 0xProto-style structure.

    ``shrink`` and ``expand`` name the glyphs actually reached by shaping;
    Recursive, for example, swaps i/l for their ``.mono`` forms in rvrn.
    """
    glyf = font["glyf"]
    # Some donors draw these bases as composites; flatten them so the outer
    # bands can be nudged point by point.
    for base in shrink + expand:
        if glyf[base].isComposite():
            pen = TTGlyphPen(None)
            flatten_glyph(base, glyf, pen)
            glyf[base] = pen.glyph()
            glyf[base].recalcBounds(glyf)
            font["hmtx"][base] = (font["hmtx"][base][0], glyf[base].xMin)
    alternates = []

    def alternate(
        base,
        suffix,
        grow_left=0,
        grow_right=0,
        protected=frozenset(),
    ):
        source = glyf[base]
        if source.numberOfContours <= 0:
            raise ValueError(f"texture healing: {base} is not a simple glyph")
        points, ends, flags = source.getCoordinates(glyf)
        if grow_left or grow_right:
            # Move only the outer bands so stems keep their weight.
            middle = (source.xMin + source.xMax) / 2
            half = (source.xMax - source.xMin) / 2
            moved = []
            for index, (x, y) in enumerate(points):
                side = (x - middle) / half
                grow = grow_left if side < 0 else grow_right
                distance = abs(side)
                if index in protected or not grow or distance <= TEXTURE_HOLD:
                    moved.append((x, y))
                    continue
                reach = min(1.0, (distance - TEXTURE_HOLD) / (TEXTURE_EDGE - TEXTURE_HOLD))
                offset = otRound(grow * reach)
                moved.append((x - offset if side < 0 else x + offset, y))
        else:
            moved = list(points)
        store_alternate(base, suffix, moved, ends, flags)

    def store_alternate(base, suffix, moved, ends, flags):
        glyph = make_glyph(moved, ends, flags)
        glyph.recalcBounds(glyf)
        normalize_overlap(glyph)
        name = base + suffix
        glyf[name] = glyph
        font["hmtx"][name] = (font["hmtx"][base][0], glyph.xMin)
        alternates.append(name)

    slant = math.tan(math.radians(-font["post"].italicAngle))
    for base in shrink:
        glyph = glyf[base]
        glyph.recalcBounds(glyf)
        amount = otRound((glyph.xMax - glyph.xMin) * TEXTURE_SHRINK_AMOUNT)
        points, ends, _ = glyph.getCoordinates(glyf)
        protected = texture_stem_points(points, ends, slant)
        alternate(base, ".tlh.left", grow_right=-amount, protected=protected)
        alternate(base, ".tlh.right", grow_left=-amount, protected=protected)
        alternate(
            base,
            ".tlh.both",
            grow_left=-amount,
            grow_right=-amount,
            protected=protected,
        )
    for base in expand:
        glyph = glyf[base]
        glyph.recalcBounds(glyf)
        grow = otRound((glyph.xMax - glyph.xMin) * TEXTURE_EXPAND_AMOUNT)
        points, ends, flags = glyph.getCoordinates(glyf)
        edges = texture_stem_edges(points, ends, slant)

        # The middle stem moves half-way when one outer stem expands, so both
        # counters widen evenly instead of one side looking lopsided.
        for suffix, shifts in (
            (".tlh.left", (-grow, -grow / 2, 0)),
            (".tlh.right", (0, grow / 2, grow)),
            (".tlh.both", (-grow, 0, grow)),
        ):
            moved = []
            for x, y in points:
                sheared = x - slant * y
                moved.append((otRound(texture_stem_warp(sheared, edges, shifts) + slant * y), y))
            store_alternate(base, suffix, moved, ends, flags)

    order = list(font.getGlyphOrder())
    for name in alternates:
        if name not in order:
            order.append(name)
    font.setGlyphOrder(order)

    def glyph_class(names):
        return " ".join(names)

    shrink_left = [f"{name}.tlh.left" for name in shrink]
    shrink_right = [f"{name}.tlh.right" for name in shrink]
    shrink_both = [f"{name}.tlh.both" for name in shrink]
    expand_left = [f"{name}.tlh.left" for name in expand]
    expand_right = [f"{name}.tlh.right" for name in expand]
    expand_both = [f"{name}.tlh.both" for name in expand]
    feature = f"""
@defaults_expand = [{glyph_class(expand)}];
@defaults_shrink = [{glyph_class(shrink)}];
@expanded_to_both = [{glyph_class(expand_both)}];
@expanded_to_left = [{glyph_class(expand_left)}];
@expanded_to_right = [{glyph_class(expand_right)}];
@shrinked_to_both = [{glyph_class(shrink_both)}];
@shrinked_to_left = [{glyph_class(shrink_left)}];
@shrinked_to_right = [{glyph_class(shrink_right)}];
@can_give_space_without_substitute = [{glyph_class(TEXTURE_SPACE_GIVERS)}];

feature calt {{
  lookup expandRight_shrinkBoth_expandLeft {{
    sub @defaults_expand' @defaults_shrink @defaults_expand by @expanded_to_right;
    sub @expanded_to_right @defaults_shrink' @defaults_expand by @shrinked_to_both;
    sub @expanded_to_right @shrinked_to_both @defaults_expand' by @expanded_to_left;
  }} expandRight_shrinkBoth_expandLeft;

  lookup shrinkLeft_expandBoth_shrinkRight {{
    sub @defaults_shrink' @defaults_expand @defaults_shrink by @shrinked_to_left;
    sub @shrinked_to_left @defaults_expand' @defaults_shrink by @expanded_to_both;
    sub @shrinked_to_left @expanded_to_both @defaults_shrink' by @shrinked_to_right;
  }} shrinkLeft_expandBoth_shrinkRight;

  lookup canGiveSpaceWithoutSubstitute_expandBoth_shrinkRight {{
    sub @can_give_space_without_substitute @defaults_expand' @defaults_shrink by @expanded_to_both;
    sub @can_give_space_without_substitute @expanded_to_both @defaults_shrink' by @shrinked_to_right;
  }} canGiveSpaceWithoutSubstitute_expandBoth_shrinkRight;

  lookup shrinkLeft_expandBoth_canGiveSpaceWithoutSubstitute {{
    sub @defaults_shrink' @defaults_expand @can_give_space_without_substitute by @shrinked_to_left;
    sub @shrinked_to_left @defaults_expand' @can_give_space_without_substitute by @expanded_to_both;
  }} shrinkLeft_expandBoth_canGiveSpaceWithoutSubstitute;

  lookup canGiveSpaceWithoutSubstitute_expandBoth_canGiveSpaceWithoutSubstitute {{
    sub @can_give_space_without_substitute @defaults_expand' @can_give_space_without_substitute by @expanded_to_both;
  }} canGiveSpaceWithoutSubstitute_expandBoth_canGiveSpaceWithoutSubstitute;

  lookup shrinkLeft_expandLeft {{
    ignore sub @defaults_shrink @defaults_expand @defaults_shrink';
    ignore sub @defaults_shrink @defaults_expand' @defaults_shrink;
    ignore sub @defaults_shrink' @defaults_expand @defaults_shrink;
    ignore sub @defaults_shrink @defaults_expand @can_give_space_without_substitute';
    ignore sub @defaults_shrink @defaults_expand' @can_give_space_without_substitute;
    ignore sub @defaults_shrink' @defaults_expand @can_give_space_without_substitute;
    sub @defaults_shrink' @defaults_expand by @shrinked_to_left;
    sub @shrinked_to_left @defaults_expand' by @expanded_to_left;
  }} shrinkLeft_expandLeft;

  lookup expandRight_shrinkRight {{
    ignore sub @defaults_shrink @defaults_expand' @defaults_shrink;
    ignore sub @defaults_shrink' @defaults_expand @defaults_shrink;
    ignore sub @defaults_expand @defaults_shrink' @defaults_expand;
    ignore sub @defaults_expand' @defaults_shrink @defaults_expand;
    ignore sub @can_give_space_without_substitute @defaults_expand @defaults_shrink';
    ignore sub @can_give_space_without_substitute @defaults_expand' @defaults_shrink;
    sub @defaults_expand' @defaults_shrink by @expanded_to_right;
    sub @expanded_to_right @defaults_shrink' by @shrinked_to_right;
  }} expandRight_shrinkRight;

  lookup canGiveSpaceWithoutSubstitute_expandLeft {{
    ignore sub @can_give_space_without_substitute @defaults_expand' @defaults_shrink;
    sub @can_give_space_without_substitute @defaults_expand' by @expanded_to_left;
  }} canGiveSpaceWithoutSubstitute_expandLeft;

  lookup expandRight_canGiveSpaceWithoutSubstitute {{
    ignore sub @can_give_space_without_substitute @defaults_expand' @can_give_space_without_substitute;
    ignore sub @defaults_shrink @defaults_expand' @can_give_space_without_substitute;
    sub @defaults_expand' @can_give_space_without_substitute by @expanded_to_right;
  }} expandRight_canGiveSpaceWithoutSubstitute;
}} calt;
"""
    buffer = BytesIO()
    extend_vertical_metrics(font)
    font.save(buffer, reorderTables=False)
    buffer.seek(0)
    temp = TTFont(buffer)
    del temp["GSUB"]
    addOpenTypeFeaturesFromString(temp, feature)
    temp_gsub = temp["GSUB"].table
    temp_calt = next(
        record for record in temp_gsub.FeatureList.FeatureRecord if record.FeatureTag == "calt"
    )
    main_gsub = font["GSUB"].table
    offset = len(main_gsub.LookupList.Lookup)
    for lookup in temp_gsub.LookupList.Lookup:
        copied = deepcopy(lookup)
        for subtable in copied.SubTable:
            for record in getattr(subtable, "SubstLookupRecord", []) or []:
                record.LookupListIndex += offset
        main_gsub.LookupList.Lookup.append(copied)
    main_gsub.LookupList.LookupCount = len(main_gsub.LookupList.Lookup)
    lookup_indices = [index + offset for index in temp_calt.Feature.LookupListIndex]
    main_calt = next(
        (record for record in main_gsub.FeatureList.FeatureRecord if record.FeatureTag == "calt"),
        None,
    )
    if main_calt is None:
        # Noto-based faces have no calt feature yet; adding one keeps the rules live.
        add_feature(font, "calt", lookup_indices)
    else:
        main_calt.Feature.LookupListIndex.extend(lookup_indices)
        main_calt.Feature.LookupCount = len(main_calt.Feature.LookupListIndex)


def extend_vertical_metrics(font):
    """Cover glyphs added to a donor that ships a vmtx table.

    OTS rejects a font when vmtx has fewer entries than maxp.numGlyphs.
    """
    if "vmtx" not in font:
        return
    vmtx = font["vmtx"]
    ascent = font["hhea"].ascent
    advance = font["vhea"].advanceHeightMax
    for name in font.getGlyphOrder():
        if name in vmtx.metrics:
            continue
        glyph = font["glyf"][name]
        if glyph.numberOfContours:
            glyph.recalcBounds(font["glyf"])
            top = ascent - glyph.yMax
        else:
            top = 0
        vmtx.metrics[name] = (advance, top)


def hint_latin(path):
    """Autohint the Latin glyphs, leaving the Japanese and Nerd glyphs unhinted.

    Generated Texture Healing glyphs must be hinted as well;
    otherwise they do not snap to the same blue zones as the text around them.
    """
    path = Path(path)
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
    """Copy the project and third-party notices into the distribution folder."""
    shutil.copyfile(LICENSE, DIST / LICENSE.name)
    for path in LICENSES.iterdir():
        if path.is_dir():
            shutil.copytree(path, DIST / path.name, dirs_exist_ok=True)
        else:
            shutil.copyfile(path, DIST / path.name)
