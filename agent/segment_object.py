"""segment_object.py — Pixel-precise object segmentation using SAM 2 via Replicate.

Workflow:
  1. detect_object.py returns a center point (and optionally a bbox).
  2. This script runs SAM 2 in automatic mode — it segments every distinct
     object in the image and returns individual mask PNGs.
  3. We download all masks and pick the one that:
       a. Contains the center point (white pixel at cx,cy), AND
       b. Is the smallest such mask (= most specific object, not its container)
     If a bbox is also available, we use IoU overlap as a tiebreaker.
  4. The winning mask is saved; its path is printed to stdout.
  5. GIMP (agent_edit.py) converts the mask to a marching-ants selection.

Why automatic mode?
  The Replicate meta/sam-2 model only supports automatic mask generation —
  it does not accept point or box prompts. By running auto-mode and filtering
  by center point, we get the same result as a point prompt.

Usage:
    # With center point only (GPT-4o fallback):
    python segment_object.py <image_path> <output_mask_path> <cx> <cy>

    # With center point + bbox (Grounding DINO — uses bbox for better tiebreaking):
    python segment_object.py <image_path> <output_mask_path> <cx> <cy> <x1> <y1> <x2> <y2>

Prints the saved mask path to stdout on success, or {"error": "..."} on failure.
"""
import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

SAM2_MODEL = "meta/sam-2:fe97b453a6455861e3bac769b441ca1f1086110da7466dbb65cf1eecfd60dc83"


def log(msg):
    print(f"[SAM] {msg}", file=sys.stderr)


def _to_url(item):
    """Extract a URL string from a Replicate FileOutput object or plain string."""
    if isinstance(item, str):
        return item
    if hasattr(item, "url"):
        return item.url
    # Some versions expose __str__ as the URL
    s = str(item)
    if s.startswith("http"):
        return s
    return None


def _download(url_or_fileoutput, dest_path):
    url = _to_url(url_or_fileoutput)
    if not url:
        raise ValueError(f"expected string or FileOutput with .url, got {type(url_or_fileoutput).__name__!r}")
    urllib.request.urlretrieve(url, dest_path)


def _mask_contains_point(mask_path, cx, cy):
    """Return True if the mask PNG has a white (>128) pixel at (cx, cy)."""
    try:
        from PIL import Image
        with Image.open(mask_path) as img:
            gray = img.convert("L")
            w, h = gray.size
            if cx < 0 or cy < 0 or cx >= w or cy >= h:
                return False
            return gray.getpixel((cx, cy)) > 128
    except Exception:
        return False


def _mask_white_area(mask_path):
    """Return the number of white pixels in the mask (smaller = more specific)."""
    try:
        from PIL import Image
        import numpy as np
        with Image.open(mask_path) as img:
            arr = (np.array(img.convert("L")) > 128)
            return int(arr.sum())
    except Exception:
        return 999_999_999


def _mask_bbox_iou(mask_path, x1, y1, x2, y2):
    """Return IoU between the mask's bounding rect and the given bbox."""
    try:
        from PIL import Image
        import numpy as np
        with Image.open(mask_path) as img:
            arr = (np.array(img.convert("L")) > 128)
        ys, xs = np.where(arr)
        if len(xs) == 0:
            return 0.0
        mx1, my1, mx2, my2 = int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())
        ix1, iy1 = max(x1, mx1), max(y1, my1)
        ix2, iy2 = min(x2, mx2), min(y2, my2)
        inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
        union = (
            (x2 - x1) * (y2 - y1)
            + (mx2 - mx1) * (my2 - my1)
            - inter
        )
        return inter / union if union > 0 else 0.0
    except Exception:
        return 0.0


def run_sam2_auto_pick(image_path, cx, cy, output_mask_path, bbox=None):
    """Run SAM 2 auto-segmentation and pick the mask containing (cx, cy).

    bbox (optional): [x1,y1,x2,y2] from Grounding DINO; used for tiebreaking.
    Returns the path to the saved binary mask PNG.
    """
    import replicate

    token = os.environ.get("REPLICATE_API_TOKEN", "")
    if not token or token == "your-replicate-token-here":
        raise RuntimeError("REPLICATE_API_TOKEN is not set in the .env file.")

    log(f"Image: {image_path}  center: ({cx},{cy})  bbox: {bbox}")

    with open(image_path, "rb") as image_file:
        output = replicate.run(
            SAM2_MODEL,
            input={
                "image": image_file,
                "points_per_side": 32,
                "pred_iou_thresh": 0.88,
                "stability_score_thresh": 0.95,
                "use_m2m": True,
            },
        )

    # output: {"combined_mask": url, "individual_masks": [url, ...]}
    if isinstance(output, dict):
        individual_urls = output.get("individual_masks", [])
    else:
        raise RuntimeError(f"SAM 2 returned unexpected output type: {type(output).__name__}")

    log(f"SAM 2 returned {len(individual_urls)} individual masks")
    if not individual_urls:
        raise RuntimeError("SAM 2 returned no individual masks.")

    # Download all masks into a temp directory
    with tempfile.TemporaryDirectory() as tmpdir:
        mask_paths = []
        for i, url in enumerate(individual_urls):
            dest = os.path.join(tmpdir, f"mask_{i:04d}.png")
            try:
                _download(url, dest)
                mask_paths.append(dest)
            except Exception as e:
                log(f"  Failed to download mask {i}: {e}")

        log(f"Downloaded {len(mask_paths)} masks. Filtering by point ({cx},{cy})...")

        # Filter: keep only masks that contain (cx, cy)
        matching = [p for p in mask_paths if _mask_contains_point(p, cx, cy)]
        log(f"  {len(matching)} mask(s) contain the center point")

        if not matching:
            # Fallback: pick the mask with highest IoU with bbox if available,
            # else the smallest mask overall (most likely to be a single object)
            log("  No mask contained the center point — falling back to smallest/best-overlap mask")
            if bbox and len(bbox) >= 4:
                x1, y1, x2, y2 = bbox
                matching = sorted(mask_paths, key=lambda p: -_mask_bbox_iou(p, x1, y1, x2, y2))[:1]
            else:
                matching = sorted(mask_paths, key=_mask_white_area)[:1]

        # Among matching masks, prefer the smallest (most specific object)
        if len(matching) > 1:
            if bbox and len(bbox) >= 4:
                x1, y1, x2, y2 = bbox
                # Sort by: highest IoU first, then smallest area
                matching.sort(key=lambda p: (-_mask_bbox_iou(p, x1, y1, x2, y2), _mask_white_area(p)))
            else:
                matching.sort(key=_mask_white_area)

        best = matching[0]
        area = _mask_white_area(best)
        log(f"  Selected mask: {os.path.basename(best)} (area={area}px)")

        # Copy chosen mask to output path
        os.makedirs(os.path.dirname(output_mask_path), exist_ok=True)
        import shutil
        shutil.copy2(best, output_mask_path)

    log(f"Saved mask to: {output_mask_path}")
    return output_mask_path


def main():
    # argv: image_path output_mask_path cx cy [x1 y1 x2 y2]
    if len(sys.argv) < 5:
        print(json.dumps({
            "error": (
                "Usage:\n"
                "  segment_object.py <image> <mask_out> <cx> <cy>\n"
                "  segment_object.py <image> <mask_out> <cx> <cy> <x1> <y1> <x2> <y2>"
            )
        }))
        sys.exit(1)

    image_path = sys.argv[1]
    output_mask_path = sys.argv[2]
    try:
        cx, cy = int(sys.argv[3]), int(sys.argv[4])
    except ValueError:
        print(json.dumps({"error": "cx and cy must be integers."}))
        sys.exit(1)

    bbox = None
    if len(sys.argv) >= 9:
        try:
            bbox = [int(sys.argv[5]), int(sys.argv[6]), int(sys.argv[7]), int(sys.argv[8])]
        except ValueError:
            pass  # bbox is optional; ignore bad values

    try:
        result_path = run_sam2_auto_pick(image_path, cx, cy, output_mask_path, bbox=bbox)
        print(result_path)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
