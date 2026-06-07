"""detect_object.py — Locate objects via Grounding DINO (primary) or GPT-4o (fallback).

Detection strategy:
  1. Try Grounding DINO via Replicate (subprocess) — purpose-built, bbox-accurate.
     Returns {"bbox": [x1,y1,x2,y2], "center": [cx,cy], "label", "confidence"}.
  2. If Grounding DINO unavailable / fails, fall back to GPT-4o center-point detection.
     Returns {"center": [cx,cy]}.  SAM will use a point prompt in that case.

Running Grounding DINO in a subprocess prevents the Windows native-library crash that
occurs when `replicate` is imported inside GIMP's own process.

Output: JSON array of detections, each with at least {"center": [cx, cy]}.

Usage:
    python detect_object.py <image_path> <target_description>
"""
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI
from PIL import Image as PILImage

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

PYTHON = sys.executable
GROUNDING_DINO_SCRIPT = str(Path(__file__).parent / "detect_object_grounding.py")


def log(msg):
    print(f"[DETECT] {msg}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Primary: Grounding DINO (via subprocess so replicate import is isolated)
# ---------------------------------------------------------------------------

def _detect_with_grounding_dino_subprocess(image_path, target):
    """Call detect_object_grounding.py in a subprocess; return detections or None."""
    token = os.environ.get("REPLICATE_API_TOKEN", "")
    if not token or token == "your-replicate-token-here":
        log("No REPLICATE_API_TOKEN — skipping Grounding DINO")
        return None

    log(f"Trying Grounding DINO for '{target}'...")
    try:
        result = subprocess.run(
            [PYTHON, GROUNDING_DINO_SCRIPT, image_path, target],
            capture_output=True, text=True,
            env=os.environ.copy(), timeout=90,
        )
    except subprocess.TimeoutExpired:
        log("Grounding DINO timed out")
        return None
    except Exception as exc:
        log(f"Grounding DINO subprocess error: {exc}")
        return None

    stderr = result.stderr.strip()
    if stderr:
        log(f"Grounding DINO stderr:\n{stderr}")

    stdout = result.stdout.strip()
    if not stdout:
        log(f"Grounding DINO produced no output (exit {result.returncode})")
        return None

    try:
        data = json.loads(stdout)
    except Exception:
        log(f"Grounding DINO returned invalid JSON: {stdout[:200]}")
        return None

    if isinstance(data, dict) and "error" in data:
        log(f"Grounding DINO error: {data['error']}")
        return None

    if not isinstance(data, list) or len(data) == 0:
        log("Grounding DINO found no objects")
        return None

    log(f"Grounding DINO found {len(data)} object(s)")
    return data


# ---------------------------------------------------------------------------
# Fallback: GPT-4o center-point detection
# ---------------------------------------------------------------------------

def _detect_with_gpt4o(image_path, target):
    """Use GPT-4o to estimate center points for `target` instances.

    Returns a list of {"center": [cx, cy]} — no bbox.
    SAM 2 will use a point prompt in this case.
    """
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")

    client = OpenAI(api_key=api_key)

    img = PILImage.open(image_path)
    img_w, img_h = img.size
    log(f"Image size: {img_w}x{img_h}")

    ext = Path(image_path).suffix.lower().lstrip(".")
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else "image/png"
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()

    system_prompt = (
        "You are an object localization assistant. "
        "For each detected object instance return its center point — the single pixel "
        "that is most clearly inside the middle of the object. "
        "Respond ONLY with valid JSON — no other text. "
        "Format: [{\"center\": [cx, cy]}, ...] "
        "Rules:\n"
        "  - center: one point clearly inside the object, not on its edge.\n"
        "  - For a lamp: somewhere on the lamp body, not the cord or very edge of the shade.\n"
        "  - For a table: somewhere on the tabletop surface.\n"
        "  - Coordinates are absolute pixels with top-left = (0,0).\n"
        "  - Do NOT return bounding boxes — only center points.\n"
        "If the object is not present respond with []."
    )
    user_prompt = (
        f"Find every instance of '{target}' in this image.\n"
        f"Image size: {img_w}x{img_h} pixels (width x height).\n"
        "For each instance, return ONE point clearly inside the object body. "
        "This point will be used as a SAM foreground prompt — it just needs to land "
        "clearly inside the object."
    )

    log(f"GPT-4o fallback: detecting '{target}'")
    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ],
            },
        ],
        max_tokens=400,
    )

    content = response.choices[0].message.content.strip()
    log(f"GPT-4o response: {content}")
    content = re.sub(r"```[a-z]*\n?", "", content).strip()
    json_match = re.search(r"\[.*\]", content, re.DOTALL)
    if not json_match:
        return []

    raw = json.loads(json_match.group())
    detections = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        center = item.get("center", [])
        if not center or len(center) < 2:
            continue
        cx = max(0, min(int(center[0]), img_w - 1))
        cy = max(0, min(int(center[1]), img_h - 1))
        detections.append({"center": [cx, cy]})
        log(f"  center point: ({cx},{cy})")

    log(f"GPT-4o detected {len(detections)} object(s)")
    return detections


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def detect_objects(image_path, target):
    """Detect `target` objects in `image_path`.

    Tries Grounding DINO first (bbox+center), falls back to GPT-4o (center only).
    """
    detections = _detect_with_grounding_dino_subprocess(image_path, target)
    if detections:
        return detections

    log("Falling back to GPT-4o center-point detection")
    return _detect_with_gpt4o(image_path, target)


def main():
    if len(sys.argv) < 3:
        print(json.dumps({"error": "Usage: detect_object.py <image_path> <target>"}))
        sys.exit(1)

    image_path = sys.argv[1]
    target = sys.argv[2]

    try:
        detections = detect_objects(image_path, target)
        print(json.dumps(detections))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
