"""Build, check, and preview glass-strata scene artwork.

cd services/core && uv run python ../../scripts/art.py build
cd services/core && uv run python ../../scripts/art.py check
cd services/core && uv run python ../../scripts/art.py sheet
"""

from __future__ import annotations

import io
import re
import statistics
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
MASTERS_DIR = ROOT / "design" / "masters"
SCENES_DIR = ROOT / "packages" / "ui" / "src" / "art" / "scenes"
SCENES_TSX = ROOT / "packages" / "ui" / "src" / "art" / "scenes.tsx"
MOBILE_SCENES_TS = ROOT / "apps" / "mobile" / "src" / "scenes.gen.ts"
MOBILE_ASSETS_DIR = ROOT / "apps" / "mobile" / "assets"
SHEET_DIR = ROOT / "design" / "sheets"

MOBILE_SCENE_NAMES = (
    "door-core",
    "work-clear",
    "time-none",
    "approvals-none",
    "notices-none",
    "portal-none",
    "gone",
    "problem",
)

MOBILE_ICON_SPECS: tuple[tuple[str, int, bool], ...] = (
    ("icon.png", 1024, False),
    ("adaptive.png", 1024, True),
    ("mono.png", 1024, True),
    ("splash.png", 1024, True),
    ("notice.png", 96, True),
)

STAGE_SIZE = (864, 1080)
STAGE_LIMIT = 120 * 1024
SPOT_SIZE = (800, 600)
SPOT_LIMIT = 45 * 1024

QUALITY_MAX = 90
QUALITY_MIN = 60
SPOT_BORDER_FRAC = 0.04
SPOT_FADE_FRAC = 0.12
GROUND_TOLERANCE = 12

# Light and dark spot ground colors matching the composited pane surfaces.
THEME_GROUND: dict[str, tuple[int, int, int]] = {
    "light": (247, 250, 253),
    "dark": (21, 27, 38),
}
THEME_INK: dict[str, tuple[int, int, int]] = {
    "light": (61, 72, 91),
    "dark": (189, 197, 208),
}
THEME_RULE: dict[str, tuple[int, int, int]] = {
    "light": (222, 230, 240),
    "dark": (44, 52, 68),
}

THEMES = ("light", "dark")


def load_scene_names() -> list[str]:
    """Read SceneName literals directly from scenes.tsx so there is one source of truth."""
    text = SCENES_TSX.read_text(encoding="utf8")
    match = re.search(r"SCENE_NAMES\s*=\s*\[(.*?)\]\s*as\s*const", text, re.S)
    if not match:
        raise RuntimeError(f"Could not parse SCENE_NAMES from {SCENES_TSX}")
    return re.findall(r'"([a-z0-9-]+)"', match.group(1))


def is_stage(name: str) -> bool:
    return name.startswith("door-")


def spec_for(name: str) -> tuple[tuple[int, int], int, bool]:
    if is_stage(name):
        return STAGE_SIZE, STAGE_LIMIT, False
    return SPOT_SIZE, SPOT_LIMIT, True


def parse_stem(stem: str) -> tuple[str, str] | None:
    for theme in THEMES:
        suffix = f"-{theme}"
        if stem.endswith(suffix):
            return stem[: -len(suffix)], theme
    return None


def center_crop_box(w: int, h: int, target_w: int, target_h: int) -> tuple[int, int, int, int]:
    """Return the largest centered crop inside (w, h) matching target_w:target_h."""
    if w * target_h >= h * target_w:
        crop_h = h
        crop_w = round(h * target_w / target_h)
    else:
        crop_w = w
        crop_h = round(w * target_h / target_w)
    left = (w - crop_w) // 2
    top = (h - crop_h) // 2
    return (left, top, left + crop_w, top + crop_h)


def outer_border_median(rgb: Image.Image) -> tuple[int, int, int]:
    """Compute per-channel median RGB across the outer 4% border of a master."""
    w, h = rgb.size
    bw = max(1, int(w * SPOT_BORDER_FRAC))
    bh = max(1, int(h * SPOT_BORDER_FRAC))
    px = rgb.load()
    if px is None:
        raise RuntimeError("Could not load image pixel buffer")
    rs: list[int] = []
    gs: list[int] = []
    bs: list[int] = []
    for y in range(h):
        in_y = y < bh or y >= h - bh
        for x in range(w):
            if in_y or x < bw or x >= w - bw:
                r, g, b = px[x, y]
                rs.append(r)
                gs.append(g)
                bs.append(b)
    return (
        round(statistics.median(rs)),
        round(statistics.median(gs)),
        round(statistics.median(bs)),
    )


def smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def apply_spot_fade(rgb: Image.Image) -> Image.Image:
    """Fade the outer 12% to transparent with smoothstep so no bounding box ever shows."""
    w, h = rgb.size
    mx = w * SPOT_FADE_FRAC
    my = h * SPOT_FADE_FRAC
    fx = [smoothstep(min(x / mx, (w - 1 - x) / mx)) for x in range(w)]
    fy = [smoothstep(min(y / my, (h - 1 - y) / my)) for y in range(h)]

    alpha_bytes = bytearray(w * h)
    idx = 0
    for y in range(h):
        sy = fy[y]
        for x in range(w):
            alpha_bytes[idx] = round(255.0 * fx[x] * sy)
            idx += 1

    rgba = rgb.convert("RGBA")
    alpha_img = Image.frombytes("L", (w, h), bytes(alpha_bytes))
    rgba.putalpha(alpha_img)
    return rgba


def strip_metadata(img: Image.Image) -> Image.Image:
    """Rebuild the pixel buffer cleanly so no EXIF, ICC profile, or XMP metadata survives."""
    return Image.frombytes(img.mode, img.size, img.tobytes())


def encode_webp_within_limit(img: Image.Image, limit: int, label: str) -> tuple[bytes, int]:
    """Search WebP quality downwards from 90 to 60 until the output fits its byte limit."""
    clean = strip_metadata(img)
    last_size = 0
    for quality in range(QUALITY_MAX, QUALITY_MIN - 1, -1):
        buf = io.BytesIO()
        clean.save(buf, format="WEBP", quality=quality, method=6)
        data = buf.getvalue()
        last_size = len(data)
        if last_size <= limit:
            return data, quality
    raise ValueError(
        f"{label}: could not fit within {limit // 1024} KB even at quality {QUALITY_MIN} "
        f"(got {last_size / 1024:.1f} KB)"
    )


def level_spot_ground(
    rgb: Image.Image,
    theme: str,
    median: tuple[int, int, int],
    ground: tuple[int, int, int],
) -> Image.Image:
    """Bring the measured border median exactly to the target ground color."""
    lut: list[int] = []
    for c in range(3):
        if theme == "light":
            scale = ground[c] / median[c] if median[c] > 0 else 1.0
            lut.extend(max(0, min(255, round(v * scale))) for v in range(256))
        else:
            delta = ground[c] - median[c]
            lut.extend(max(0, min(255, v + delta)) for v in range(256))
    return rgb.point(lut)


def encode_one(master_path: Path, name: str, theme: str) -> tuple[bytes, int, tuple[int, int]]:
    (target_w, target_h), limit, is_spot = spec_for(name)
    label = master_path.name

    with Image.open(master_path) as raw:
        rgb = raw.convert("RGB")
        w, h = rgb.size

        box = center_crop_box(w, h, target_w, target_h)
        crop_w = box[2] - box[0]
        crop_h = box[3] - box[1]
        if crop_w < target_w or crop_h < target_h:
            raise ValueError(
                f"{label}: master {w}x{h} (cropped to {crop_w}x{crop_h}) is smaller than "
                f"delivered size {target_w}x{target_h}; refusing to enlarge"
            )

        cropped = rgb.crop(box)

        if is_spot:
            expected = THEME_GROUND[theme]
            median = outer_border_median(cropped)
            diffs = [abs(median[i] - expected[i]) for i in range(3)]
            if max(diffs) > GROUND_TOLERANCE:
                raise ValueError(
                    f"{label}: outer 4% median RGB {median} differs from {theme} ground "
                    f"{expected} by {tuple(diffs)} (limit {GROUND_TOLERANCE}); remake picture"
                )
            cropped = level_spot_ground(cropped, theme, median, expected)

        resized = cropped.resize((target_w, target_h), Image.Resampling.LANCZOS)
        delivered = apply_spot_fade(resized) if is_spot else resized

    data, quality = encode_webp_within_limit(delivered, limit, label)
    return data, quality, (target_w, target_h)


def build_one(master_path: Path, name: str, theme: str) -> str:
    data, quality, (target_w, target_h) = encode_one(master_path, name, theme)
    SCENES_DIR.mkdir(parents=True, exist_ok=True)
    out_path = SCENES_DIR / f"{name}-{theme}.webp"
    out_path.write_bytes(data)
    kb = len(data) / 1024
    return f"ok   {out_path.name:28s} {target_w}x{target_h}  {kb:5.1f} KB  q={quality}"


def render_mobile_scenes_ts() -> str:
    """Return Biome-formatted TypeScript mapping available mobile scenes to static WebP requires."""
    lines = [
        "/** Written by scripts/art.py build. Static requires so Metro bundles paired WebP scenes. */",
        'import type { ImageSourcePropType } from "react-native";',
        "",
        "export type MobileSceneName =",
    ]
    for idx, name in enumerate(MOBILE_SCENE_NAMES):
        end = ";" if idx == len(MOBILE_SCENE_NAMES) - 1 else ""
        lines.append(f'  | "{name}"{end}')
    lines.extend(
        [
            "",
            "export const MOBILE_SCENES: Partial<",
            "  Record<MobileSceneName, { light: ImageSourcePropType; dark: ImageSourcePropType }>",
            "> = {",
        ]
    )
    for name in MOBILE_SCENE_NAMES:
        light_ok = (SCENES_DIR / f"{name}-light.webp").is_file()
        dark_ok = (SCENES_DIR / f"{name}-dark.webp").is_file()
        if light_ok and dark_ok:
            key = f'"{name}"' if "-" in name else name
            rel = "../../../packages/ui/src/art/scenes"
            lines.append(f"  {key}: {{")
            for theme in THEMES:
                expr = f'require("{rel}/{name}-{theme}.webp") as ImageSourcePropType,'
                one_line = f"    {theme}: {expr}"
                if len(one_line) > 101:
                    lines.append(f"    {theme}:")
                    lines.append(f"      {expr}")
                else:
                    lines.append(one_line)
            lines.append("  },")
    lines.append("};")
    lines.append("")
    return "\n".join(lines)


def write_mobile_scenes() -> None:
    content = render_mobile_scenes_ts()
    MOBILE_SCENES_TS.write_text(content, encoding="utf8")
    print(f"wrote {MOBILE_SCENES_TS.relative_to(ROOT)}")


def _hex_rgb(code: str) -> tuple[int, int, int]:
    code = code.lstrip("#")
    return (int(code[0:2], 16), int(code[2:4], 16), int(code[4:6], 16))


def _vertical_gradient(size: int, top_hex: str, bottom_hex: str) -> Image.Image:
    r0, g0, b0 = _hex_rgb(top_hex)
    r1, g1, b1 = _hex_rgb(bottom_hex)
    img = Image.new("RGB", (size, size))
    draw = ImageDraw.Draw(img)
    span = max(1, size - 1)
    for y in range(size):
        t = y / span
        c = (
            round(r0 + (r1 - r0) * t),
            round(g0 + (g1 - g0) * t),
            round(b0 + (b1 - b0) * t),
        )
        draw.line((0, y, size, y), fill=c)
    return img


def _draw_mark_slabs(
    size: int,
    width_frac: float,
    *,
    monochrome: bool = False,
    on_cobalt: bool = False,
    gap_extra: float = 0.0,
) -> Image.Image:
    """Draw the three-slab Mark at 4x resolution and downsample cleanly."""
    hi = size * 4
    layer = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    # Proportions from Mark (26x26): width 22 (x 2..24), half-height 5.6, vertical pitch 5.0.
    slab_w = hi * width_frac
    half_w = slab_w / 2.0
    half_h = slab_w * (5.6 / 22.0)
    pitch = slab_w * ((5.0 + gap_extra) / 22.0)
    cx = hi / 2.0
    cy_mid = hi / 2.0

    # Bottom to top: cobalt, sea, amber.
    if monochrome:
        specs = [
            (cy_mid + pitch, (255, 255, 255, 255), None, None),
            (cy_mid, (255, 255, 255, 255), None, None),
            (cy_mid - pitch, (255, 255, 255, 255), None, None),
        ]
    else:
        cobalt_grad = ((143, 188, 255), (63, 120, 234)) if on_cobalt else ((63, 120, 234), (28, 79, 192))
        specs = [
            (cy_mid + pitch, (63, 120, 234, 255), (200, 224, 255, 245) if on_cobalt else (143, 188, 255, 220), cobalt_grad),
            (cy_mid, (92, 201, 196, 226), (225, 252, 249, 190), None),
            (cy_mid - pitch, (255, 213, 149, 236), (255, 245, 224, 210), None),
        ]

    for cy, fill, rim, grad in specs:
        poly = [
            (cx, cy - half_h),
            (cx + half_w, cy),
            (cx, cy + half_h),
            (cx - half_w, cy),
        ]
        slab = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
        d = ImageDraw.Draw(slab)
        if monochrome:
            # Cut a clean transparent gap under upper slabs so all three strata stay legible.
            gap_w = max(2, round(hi * 0.018))
            d.polygon(poly, fill=fill)
            cut = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
            cd = ImageDraw.Draw(cut)
            cd.polygon(poly, outline=(0, 0, 0, 255), width=gap_w)
            # Clear the outline region in existing lower slabs before compositing this slab.
            mask = cut.split()[3]
            blank = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
            layer.paste(blank, (0, 0), mask)
            layer = Image.alpha_composite(layer, slab)
        else:
            if grad is not None:
                # Vertical gradient inside the diamond so the bottom slab stands out on cobalt.
                mask = Image.new("L", (hi, hi), 0)
                ImageDraw.Draw(mask).polygon(poly, fill=255)
                y0, y1 = max(0, int(cy - half_h)), min(hi - 1, int(cy + half_h))
                span = max(1, y1 - y0)
                (r0, g0, b0), (r1, g1, b1) = grad
                gimg = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
                gd = ImageDraw.Draw(gimg)
                for y in range(y0, y1 + 1):
                    t = (y - y0) / span
                    c = (
                        round(r0 + (r1 - r0) * t),
                        round(g0 + (g1 - g0) * t),
                        round(b0 + (b1 - b0) * t),
                        255,
                    )
                    gd.line((0, y, hi, y), fill=c)
                slab.paste(gimg, (0, 0), mask)
            else:
                d.polygon(poly, fill=fill)
            if rim is not None:
                edge_w = max(2, round(hi * 0.009))
                d.line([poly[3], poly[0], poly[1]], fill=rim, width=edge_w, joint="curve")
            layer = Image.alpha_composite(layer, slab)

    return layer.resize((size, size), Image.Resampling.LANCZOS)


def cmd_icons() -> int:
    MOBILE_ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. icon.png: 1024, no alpha, cobalt gradient ground + 62% slabs with bright lower edge.
    bg = _vertical_gradient(1024, "#3F78EA", "#1C4FC0").convert("RGBA")
    fg = _draw_mark_slabs(1024, 0.62, on_cobalt=True)
    icon_img = Image.alpha_composite(bg, fg).convert("RGB")
    strip_metadata(icon_img).save(MOBILE_ASSETS_DIR / "icon.png", format="PNG")
    print("ok   apps/mobile/assets/icon.png      1024x1024  RGB")

    # 2. adaptive.png: 1024, transparent, slabs inside middle 60%.
    adaptive = _draw_mark_slabs(1024, 0.56, on_cobalt=True)
    strip_metadata(adaptive).save(MOBILE_ASSETS_DIR / "adaptive.png", format="PNG")
    print("ok   apps/mobile/assets/adaptive.png  1024x1024  RGBA")

    # 3. mono.png: 1024, transparent, white slabs parted by a gap.
    mono = _draw_mark_slabs(1024, 0.56, monochrome=True, gap_extra=1.2)
    strip_metadata(mono).save(MOBILE_ASSETS_DIR / "mono.png", format="PNG")
    print("ok   apps/mobile/assets/mono.png      1024x1024  RGBA")

    # 4. splash.png: 1024, transparent, slabs at 80% width.
    splash = _draw_mark_slabs(1024, 0.80)
    strip_metadata(splash).save(MOBILE_ASSETS_DIR / "splash.png", format="PNG")
    print("ok   apps/mobile/assets/splash.png    1024x1024  RGBA")

    # 5. notice.png: 96, transparent, white silhouette for Android status bar.
    notice = _draw_mark_slabs(96, 0.78, monochrome=True, gap_extra=1.6)
    strip_metadata(notice).save(MOBILE_ASSETS_DIR / "notice.png", format="PNG")
    print("ok   apps/mobile/assets/notice.png       96x96    RGBA")
    return 0


def cmd_build() -> int:
    scene_names = set(load_scene_names())
    if not MASTERS_DIR.is_dir():
        print(f"error: masters directory missing: {MASTERS_DIR}", file=sys.stderr)
        return 1

    masters = sorted(MASTERS_DIR.glob("*.png"))
    if not masters:
        print(f"error: no master PNGs found in {MASTERS_DIR}", file=sys.stderr)
        return 1

    grouped: dict[str, dict[str, Path]] = {}
    for path in masters:
        parsed = parse_stem(path.stem)
        if not parsed:
            continue
        name, theme = parsed
        if name not in scene_names:
            # Skip non-scene masters such as app-icon.
            continue
        grouped.setdefault(name, {})[theme] = path

    errors: list[str] = []
    # Write light and dark together so scenes/ never holds an unpaired WebP.
    SCENES_DIR.mkdir(parents=True, exist_ok=True)
    for name, paths in sorted(grouped.items()):
        missing = [t for t in THEMES if t not in paths]
        if missing:
            missing_list = ", ".join(missing)
            print(f"note {name:28s} skipped unpaired master (missing {missing_list})")
            for present in paths:
                stale = SCENES_DIR / f"{name}-{present}.webp"
                if stale.is_file():
                    stale.unlink()
            continue

        encoded: dict[str, tuple[bytes, int, tuple[int, int]]] = {}
        failed = False
        for theme in THEMES:
            try:
                encoded[theme] = encode_one(paths[theme], name, theme)
            except ValueError as err:
                errors.append(str(err))
                print(f"FAIL {err}", file=sys.stderr)
                failed = True

        if failed:
            for theme in THEMES:
                stale = SCENES_DIR / f"{name}-{theme}.webp"
                if stale.is_file():
                    stale.unlink()
            continue

        for theme in THEMES:
            data, quality, (target_w, target_h) = encoded[theme]
            out_path = SCENES_DIR / f"{name}-{theme}.webp"
            out_path.write_bytes(data)
            kb = len(data) / 1024
            print(f"ok   {out_path.name:28s} {target_w}x{target_h}  {kb:5.1f} KB  q={quality}")

    write_mobile_scenes()
    return 1 if errors else 0


def cmd_check() -> int:
    scene_names = load_scene_names()
    known = set(scene_names)
    errors: list[str] = []
    failed_scenes: set[str] = set()

    existing = sorted(SCENES_DIR.iterdir()) if SCENES_DIR.is_dir() else []
    for path in existing:
        if not path.is_file() or path.suffix != ".webp":
            errors.append(f"{path.name}: unexpected entry in scenes/ (expected .webp)")
            continue
        parsed = parse_stem(path.stem)
        if not parsed or parsed[0] not in known:
            errors.append(f"{path.name}: not a known SceneName")
            continue
        name, _theme = parsed
        expected_size, limit, is_spot = spec_for(name)
        byte_size = path.stat().st_size
        if byte_size > limit:
            errors.append(
                f"{path.name}: {byte_size / 1024:.1f} KB exceeds {limit // 1024} KB limit"
            )
            failed_scenes.add(name)
        try:
            with Image.open(path) as img:
                if img.size != expected_size:
                    errors.append(
                        f"{path.name}: size {img.size[0]}x{img.size[1]} != "
                        f"{expected_size[0]}x{expected_size[1]}"
                    )
                    failed_scenes.add(name)
                has_alpha = "A" in img.getbands()
                if is_spot and not has_alpha:
                    errors.append(f"{path.name}: spot must have an alpha channel")
                    failed_scenes.add(name)
                if is_spot and has_alpha:
                    rgba = img.convert("RGBA")
                    w, h = rgba.size
                    corners = ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))
                    bad_corners = [c for c in corners if rgba.getpixel(c)[3] != 0]
                    if bad_corners:
                        errors.append(
                            f"{path.name}: spot corners {bad_corners} have non-zero alpha"
                        )
                        failed_scenes.add(name)
                if not is_spot and has_alpha:
                    errors.append(f"{path.name}: stage must be opaque (no alpha channel)")
                    failed_scenes.add(name)
                for meta_key in ("exif", "icc_profile", "xmp"):
                    if img.info.get(meta_key):
                        errors.append(f"{path.name}: contains stripped metadata key '{meta_key}'")
                        failed_scenes.add(name)
        except OSError as err:
            errors.append(f"{path.name}: unreadable image ({err})")
            failed_scenes.add(name)

    for name in scene_names:
        light_path = SCENES_DIR / f"{name}-light.webp"
        dark_path = SCENES_DIR / f"{name}-dark.webp"
        has_light = light_path.is_file()
        has_dark = dark_path.is_file()

        if has_light and has_dark:
            if name not in failed_scenes:
                ls = light_path.stat().st_size / 1024
                ds = dark_path.stat().st_size / 1024
                print(f"ok            {name:18s} light={ls:5.1f} KB  dark={ds:5.1f} KB")
        elif not has_light and not has_dark:
            print(f"still to come {name}")
        else:
            if not has_light:
                errors.append(f"{name}-light.webp: missing")
            if not has_dark:
                errors.append(f"{name}-dark.webp: missing")

    expected_ts = render_mobile_scenes_ts()
    if not MOBILE_SCENES_TS.is_file() or MOBILE_SCENES_TS.read_text(encoding="utf8") != expected_ts:
        errors.append(
            f"{MOBILE_SCENES_TS.relative_to(ROOT)}: out of date; run art.py build"
        )
    else:
        print(f"ok            {MOBILE_SCENES_TS.relative_to(ROOT)}")

    for fname, side, want_alpha in MOBILE_ICON_SPECS:
        icon_path = MOBILE_ASSETS_DIR / fname
        if not icon_path.is_file():
            errors.append(f"{icon_path.relative_to(ROOT)}: missing; run art.py icons")
            continue
        try:
            with Image.open(icon_path) as img:
                if img.size != (side, side):
                    errors.append(
                        f"{fname}: size {img.size[0]}x{img.size[1]} != {side}x{side}"
                    )
                has_alpha = "A" in img.getbands()
                if want_alpha and not has_alpha:
                    errors.append(f"{fname}: expected transparent RGBA PNG")
                if not want_alpha and has_alpha:
                    errors.append(f"{fname}: expected opaque PNG without alpha")
                if img.size == (side, side) and has_alpha == want_alpha:
                    print(f"ok            {icon_path.relative_to(ROOT)}")
        except OSError as err:
            errors.append(f"{fname}: unreadable image ({err})")

    for err in errors:
        print(f"FAIL {err}", file=sys.stderr)

    return 1 if errors else 0


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNS.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def build_sheet(theme: str) -> Path:
    bg = THEME_GROUND[theme]
    ink = THEME_INK[theme]
    rule = THEME_RULE[theme]

    files = sorted(SCENES_DIR.glob(f"*-{theme}.webp")) if SCENES_DIR.is_dir() else []
    cols = 3
    cell_w = 420
    thumb_max_w = 380
    thumb_max_h = 340
    caption_h = 44
    cell_h = thumb_max_h + caption_h + 24
    pad = 28
    gap = 20

    rows = max(1, (len(files) + cols - 1) // cols)
    sheet_w = pad * 2 + cols * cell_w + (cols - 1) * gap
    sheet_h = pad * 2 + rows * cell_h + (rows - 1) * gap

    canvas = Image.new("RGB", (sheet_w, sheet_h), bg)
    draw = ImageDraw.Draw(canvas)
    font = load_font(16)

    if not files:
        draw.text((pad, pad), f"No {theme} scenes built yet.", fill=ink, font=font)

    for idx, path in enumerate(files):
        col = idx % cols
        row = idx // cols
        x0 = pad + col * (cell_w + gap)
        y0 = pad + row * (cell_h + gap)

        draw.rounded_rectangle(
            (x0, y0, x0 + cell_w, y0 + cell_h),
            radius=14,
            fill=bg,
            outline=rule,
            width=1,
        )

        with Image.open(path) as img:
            orig_w, orig_h = img.size
            scale = min(thumb_max_w / orig_w, thumb_max_h / orig_h)
            tw = round(orig_w * scale)
            th = round(orig_h * scale)
            rgba = img.convert("RGBA").resize((tw, th), Image.Resampling.LANCZOS)

        px = x0 + (cell_w - tw) // 2
        py = y0 + 12 + (thumb_max_h - th) // 2
        canvas.paste(rgba, (px, py), rgba)

        scene_name = path.stem[: -(len(theme) + 1)]
        kb = path.stat().st_size / 1024
        label = f"{scene_name}  ({orig_w}x{orig_h}, {kb:.1f} KB)"
        bbox = draw.textbbox((0, 0), label, font=font)
        text_w = bbox[2] - bbox[0]
        draw.text(
            (x0 + (cell_w - text_w) // 2, y0 + thumb_max_h + 24),
            label,
            fill=ink,
            font=font,
        )

    SHEET_DIR.mkdir(parents=True, exist_ok=True)
    out = SHEET_DIR / f"scenes-{theme}.png"
    canvas.save(out)
    return out


def cmd_sheet() -> int:
    for theme in THEMES:
        out = build_sheet(theme)
        print(f"wrote {out.relative_to(ROOT)}")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in {"build", "check", "sheet", "icons"}:
        print("usage: art.py <build|check|sheet|icons>", file=sys.stderr)
        return 2
    cmd = argv[1]
    if cmd == "build":
        return cmd_build()
    if cmd == "check":
        return cmd_check()
    if cmd == "icons":
        return cmd_icons()
    return cmd_sheet()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
