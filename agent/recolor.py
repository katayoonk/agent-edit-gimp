"""recolor.py — AI recolor via gpt-image-1.5.

Usage (called by the GIMP executor via subprocess):
    python recolor.py <image_path> <output_path> <params_json> [referent [mask_path]]

params_json is a JSON object with planner edit_params, e.g.:
    {"hue_shift": -30.0, "saturation_change": 0.0, "lightness_change": 0.0}

mask_path (optional): path to a SAM binary mask PNG (white=pixels to recolor).
  When provided, only the masked region is sent to GPT-image for editing.
"""
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from gpt_image_edit import run_gpt_image_edit

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


def log(msg):
    print(f"[RECOLOR] {msg}", file=sys.stderr)


def _strength_label(value, low="slightly", high="noticeably"):
    magnitude = abs(float(value))
    if magnitude >= 40:
        return high
    if magnitude >= 15:
        return "moderately"
    return low


def build_recolor_prompt(params, referent=""):
    """Turn planner edit_params into a natural-language gpt-image prompt."""
    target = str(params.get("target", "")).strip()
    target_color = str(params.get("target_color", "")).strip()

    if target and target_color:
        return (
            "This is a photo editing task. "
            f"Change the color of the {target} to {target_color}. "
            f"Only recolor the {target} — keep every other part of the image "
            "exactly the same, including lighting, shadows, texture, and composition. "
            "Do not remove, add, or move objects. "
            "Keep any white/padded borders around the edges exactly as they are."
        )

    hue = float(params.get("hue_shift", 0.0))
    saturation = float(params.get("saturation_change", 0.0))
    lightness = float(params.get("lightness_change", 0.0))
    red_adj = float(params.get("red_adjustment", 0.0))
    yellow_adj = float(params.get("yellow_adjustment", 0.0))

    warmth = hue + red_adj + yellow_adj
    scope = target or referent.strip() or "the image"

    parts = [
        "This is a photo editing task.",
        f"Recolor {scope} as follows:",
    ]

    if warmth > 0:
        parts.append(
            f"Make it {_strength_label(warmth)} warmer with richer red and yellow tones."
        )
    elif warmth < 0:
        parts.append(
            f"Make it {_strength_label(warmth)} cooler with richer blue and cyan tones."
        )

    if saturation > 0:
        parts.append(f"Increase color saturation {_strength_label(saturation)}.")
    elif saturation < 0:
        parts.append(f"Decrease color saturation {_strength_label(saturation)}.")

    if lightness > 0:
        parts.append(f"Make colors {_strength_label(lightness)} lighter/brighter.")
    elif lightness < 0:
        parts.append(f"Make colors {_strength_label(lightness)} darker.")

    if warmth == 0 and saturation == 0 and lightness == 0:
        parts.append("Apply a subtle, natural color adjustment.")

    if target:
        parts.append(
            f"Only modify the {target}; keep all other parts of the image unchanged."
        )
    else:
        parts.append("Preserve white or near-white backgrounds — do not tint paper or neutral areas.")

    parts.extend([
        "Do not change composition, add objects, or remove objects.",
        "Keep any white/padded borders around the edges exactly as they are.",
    ])
    return " ".join(parts)


def main():
    if len(sys.argv) < 4:
        print(
            "Usage: python recolor.py <image_path> <output_path> <params_json> [referent]",
            file=sys.stderr,
        )
        sys.exit(1)

    image_path = sys.argv[1]
    output_path = sys.argv[2]
    params = json.loads(sys.argv[3])
    referent = sys.argv[4] if len(sys.argv) > 4 else ""
    mask_path = sys.argv[5] if len(sys.argv) > 5 else None

    if not isinstance(params, dict):
        print(json.dumps({"error": "params_json must be a JSON object"}))
        sys.exit(1)

    if mask_path:
        log(f"Mask path provided: {mask_path}")

    try:
        prompt = build_recolor_prompt(params, referent)
        run_gpt_image_edit(image_path, output_path, prompt, log=log, mask_path=mask_path)
        print(output_path)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
