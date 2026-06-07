"""remove_object.py — AI object removal.

Usage (called by the GIMP executor via subprocess):
    python remove_object.py <image_path> <target> <fill_prompt> <output_path> [removal_type]

Prints the output path to stdout on success so the caller can load it.

Two execution paths
-------------------
1. COLOR-BASED removal  (e.g. "pink ink", "red stain", "blue mark")
   When removal_type="color" we build a precise HSV-range mask in PIL/numpy
   and composite the background color over the matched pixels.  No API calls,
   runs in <1 s, and is far more accurate for interleaved ink strokes.

2. OBJECT-BASED removal  (e.g. "cup", "watermark", "inkwell")
   A single gpt-image-1.5 call with a precise removal prompt.
   The model identifies the object from the description and fills the area
   with a natural background continuation.
"""
import sys
import os
import json
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from PIL import Image as PILImage

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

from gpt_image_edit import run_gpt_image_edit

# ---------------------------------------------------------------------------
# HSV color ranges for color-based detection
# h: (min_deg, max_deg) — range wraps when min > max (e.g. red crosses 0°)
# s_min / v_min: saturation / value thresholds (0.0–1.0)
# ---------------------------------------------------------------------------
# Words that indicate a discrete physical object → must use SAM+LaMa even if
# the target also mentions a color (e.g. "pink ink bottle", "red cup").
OBJECT_NOUNS = {
    "bottle", "jar", "can", "cup", "mug", "glass", "bowl", "plate", "pot",
    "box", "bag", "bin", "basket", "tray",
    "book", "notebook", "paper", "document", "card",
    "pen", "pencil", "brush", "eraser", "marker", "tool",
    "phone", "laptop", "computer", "monitor", "screen", "keyboard", "mouse",
    "camera", "cable", "charger",
    "car", "truck", "bus", "bike", "bicycle", "vehicle",
    "person", "man", "woman", "child", "people", "face", "hand", "body",
    "dog", "cat", "bird", "animal",
    "table", "chair", "desk", "shelf", "door", "window", "wall", "floor",
    "clock", "frame", "vase", "plant", "tree", "pot",
    "watermark", "logo", "text", "label", "stamp", "sticker", "sign",
    "shadow", "reflection", "object",
    # ink containers / calligraphy tools
    "inkwell", "inkpot", "ink pot", "well", "stone", "pebble", "disc",
    "tablet", "block", "slab", "rock", "eraser", "cap", "lid", "cork",
}

COLOR_RANGES = {
    "pink":    {"h": (280, 355), "s_min": 0.15, "v_min": 0.20},
    "magenta": {"h": (275, 345), "s_min": 0.20, "v_min": 0.20},
    "crimson": {"h": (330, 360), "s_min": 0.30, "v_min": 0.20},
    "red":     {"h": (345, 15),  "s_min": 0.30, "v_min": 0.20},
    "orange":  {"h": (10,  45),  "s_min": 0.35, "v_min": 0.30},
    "yellow":  {"h": (45,  75),  "s_min": 0.35, "v_min": 0.35},
    "green":   {"h": (80,  170), "s_min": 0.25, "v_min": 0.15},
    "blue":    {"h": (180, 250), "s_min": 0.25, "v_min": 0.15},
    "cyan":    {"h": (165, 200), "s_min": 0.25, "v_min": 0.25},
    "teal":    {"h": (165, 195), "s_min": 0.25, "v_min": 0.20},
    "purple":  {"h": (245, 290), "s_min": 0.20, "v_min": 0.15},
    "violet":  {"h": (250, 295), "s_min": 0.20, "v_min": 0.15},
    "brown":   {"h": (10,  35),  "s_min": 0.25, "v_min": 0.10},
}


def log(msg):
    print(f"[REMOVE_OBJECT] {msg}", file=sys.stderr)



# ===========================================================================
# PATH 1 — Color-based removal (no API)
# ===========================================================================

def _target_contains_object_noun(target_lower):
    """Return True if the target describes a discrete physical object.

    Checks individual words AND substrings so that compound nouns like
    'inkwell', 'inkpot', 'ink stone' are all detected correctly.
    """
    words = set(target_lower.split())
    if words & OBJECT_NOUNS:
        return True
    # Substring check for compound / hyphenated nouns
    for noun in OBJECT_NOUNS:
        if noun in target_lower:
            return True
    return False


def match_color_in_target(target):
    """Return (color_name, ranges) if target names a color-based substance to remove.

    Returns (None, None) when the target contains an OBJECT NOUN even if it
    also mentions a color — e.g. "pink ink bottle" should use SAM+LaMa, not
    color replacement.  Only "pure color/substance" targets like "pink ink",
    "red stain", or "blue marks" use the color path.
    """
    lower = target.lower()
    if _target_contains_object_noun(lower):
        return None, None  # has an object noun → use SAM+LaMa
    for name, ranges in COLOR_RANGES.items():
        if name in lower:
            return name, ranges
    return None, None


def build_color_mask(image_path, ranges):
    """Build a binary numpy mask for pixels matching the HSV color range.

    Returns a uint8 array (H×W) with 255 where color matches, 0 elsewhere.
    """
    img = PILImage.open(image_path).convert("RGB")
    arr = np.array(img, dtype=np.float32) / 255.0
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    delta = maxc - minc

    # Hue in degrees [0, 360)
    eps = 1e-8
    h = np.zeros_like(r)
    m_r = (maxc == r) & (delta > eps)
    m_g = (maxc == g) & (delta > eps)
    m_b = (maxc == b) & (delta > eps)
    h[m_r] = (60.0 * ((g[m_r] - b[m_r]) / delta[m_r])) % 360.0
    h[m_g] = (60.0 * ((b[m_g] - r[m_g]) / delta[m_g] + 2.0)) % 360.0
    h[m_b] = (60.0 * ((r[m_b] - g[m_b]) / delta[m_b] + 4.0)) % 360.0

    s = np.where(maxc > eps, delta / np.where(maxc > eps, maxc, 1.0), 0.0)
    v = maxc

    h_min, h_max = ranges["h"]
    if h_min <= h_max:
        hue_ok = (h >= h_min) & (h <= h_max)
    else:  # wraps around 360° (e.g. red: 345–15)
        hue_ok = (h >= h_min) | (h <= h_max)

    matched = hue_ok & (s >= ranges["s_min"]) & (v >= ranges["v_min"])
    return (matched * 255).astype(np.uint8)


def sample_background_color(image_path):
    """Estimate background color by sampling the image edges."""
    img = PILImage.open(image_path).convert("RGB")
    w, h = img.size
    samples = []
    step = max(1, min(w, h) // 20)
    for x in range(0, w, step):
        samples.append(img.getpixel((x, 2)))
        samples.append(img.getpixel((x, h - 3)))
    for y in range(0, h, step):
        samples.append(img.getpixel((2, y)))
        samples.append(img.getpixel((w - 3, y)))
    # Median per channel (robust to dark borders or ink near edges)
    rs = sorted(p[0] for p in samples)
    gs = sorted(p[1] for p in samples)
    bs = sorted(p[2] for p in samples)
    n = len(samples)
    return (rs[n // 2], gs[n // 2], bs[n // 2])


def apply_color_removal(image_path, color_name, ranges, output_path):
    """Replace target-colored pixels with the sampled background color.

    Steps:
    1. Build HSV color mask (numpy, fast).
    2. Slightly dilate the mask (MaxFilter) to cover antialiased edges.
    3. Lightly blur the mask edges (GaussianBlur) for smooth blending.
    4. Sample background color from image border pixels.
    5. PIL composite: mask=255 → background, mask=0 → original.
    """
    log(f"Color-based removal: targeting '{color_name}' pixels")
    mask_array = build_color_mask(image_path, ranges)
    white_px = int((mask_array == 255).sum())
    log(f"Color mask: {white_px} matching pixels")

    if white_px == 0:
        raise RuntimeError(
            f"No pixels matching color '{color_name}' found in the image."
        )

    mask_img = PILImage.fromarray(mask_array, mode="L")

    # Dilate by 3 px to capture antialiased ink edges
    mask_img = mask_img.filter(ImageFilter.MaxFilter(size=5))
    # Soften edge for smooth blending
    mask_img = mask_img.filter(ImageFilter.GaussianBlur(radius=1))

    bg_color = sample_background_color(image_path)
    log(f"Sampled background color: RGB{bg_color}")

    original = PILImage.open(image_path).convert("RGB")
    bg_fill = PILImage.new("RGB", original.size, bg_color)

    # composite(foreground, background, mask): mask=255 → foreground, mask=0 → background
    # We want mask=255 → bg_fill (erase), mask=0 → original (keep)
    result = PILImage.composite(bg_fill, original, mask_img)
    result.save(output_path, "PNG")
    log(f"Saved color-removed image to {output_path}")


# ===========================================================================
# PATH 2 — gpt-image-1.5 object removal (single call, no mask)
# ===========================================================================

def run_gpt_image_removal(image_path, target, output_path):
    """Remove a named object using gpt-image-1.5 /images/edits."""
    prompt = (
        f"This is a photo editing task. Remove the {target} from the image. "
        f"Replace the area where the {target} was with a clean, natural-looking "
        "background that matches the surrounding area. "
        "Do not change anything else in the image. "
        "Keep any white/padded borders around the edges exactly as they are."
    )
    run_gpt_image_edit(image_path, output_path, prompt, log=log)


# ===========================================================================
# Entry point — selects path based on target
# ===========================================================================

def run_removal(image_path, target, fill_prompt, output_path, explicit_type=None):
    """Route to color removal or ML object removal.

    explicit_type ("color" | "object") comes from the planner and takes
    priority.  When not provided (e.g. CLI testing), we fall back to the
    keyword heuristic so the script still works standalone.
    """
    if explicit_type == "color":
        use_color = True
    elif explicit_type == "object":
        use_color = False
    else:
        # Fallback heuristic for standalone CLI use only
        color_name, _ranges = match_color_in_target(target)
        use_color = color_name is not None

    if use_color:
        color_name, ranges = match_color_in_target(target)
        if color_name is None:
            # planner said "color" but we can't identify which — default to object path
            log(f"[WARN] removal_type=color but no known color found in '{target}' — falling back to object removal")
            use_color = False
        else:
            log(f"removal_type=color — replacing '{color_name}' pixels (no API needed)")
            apply_color_removal(image_path, color_name, ranges, output_path)
            return

    log(f"removal_type=object — using gpt-image-1.5 for '{target}'")
    run_gpt_image_removal(image_path, target, output_path)


def main():
    if len(sys.argv) < 5:
        print(
            "Usage: python remove_object.py <image_path> <target> <fill_prompt> <output_path> [removal_type]",
            file=sys.stderr,
        )
        sys.exit(1)

    image_path = sys.argv[1]
    target = sys.argv[2]
    fill_prompt = sys.argv[3]
    output_path = sys.argv[4]
    # removal_type passed explicitly by the executor; fall back to keyword
    # heuristic only when called without it (e.g. manual CLI testing).
    explicit_type = sys.argv[5].strip().lower() if len(sys.argv) > 5 else None

    try:
        run_removal(image_path, target, fill_prompt, output_path,
                    explicit_type=explicit_type)
        print(output_path)
    except Exception as exc:
        log(f"Error: {exc}")
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
