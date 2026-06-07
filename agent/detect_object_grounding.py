"""detect_object_grounding.py — Object detection via Grounding DINO on Replicate.

Grounding DINO is purpose-built for open-vocabulary, text-guided object detection.
It accepts any natural language query ("lamp", "floor lamp next to wall") and returns
accurate bounding boxes — far more reliably than asking GPT-4o for coordinates.

This script runs in its own subprocess so that the `replicate` import is isolated
from GIMP's process (avoids the Windows native-library access-violation crash).

Output: JSON array of detections, each with:
  {"bbox": [x1,y1,x2,y2], "center": [cx,cy], "label": "...", "confidence": 0.85}

Usage:
    python detect_object_grounding.py <image_path> <target_description>
"""
import base64
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

GROUNDING_DINO_MODEL = "adirik/grounding-dino:efd10a8ddc57ea28773327e881ce95e20cc1d734c589f7dd01d2036921ed78aa"


def log(msg):
    print(f"[GDINO] {msg}", file=sys.stderr)


def detect_with_grounding_dino(image_path, target, box_threshold=0.25, text_threshold=0.25):
    """Run Grounding DINO on Replicate and return detected bboxes.

    Returns a list of {"bbox": [x1,y1,x2,y2], "center": [cx,cy], "label", "confidence"}.
    """
    import replicate

    token = os.environ.get("REPLICATE_API_TOKEN", "")
    if not token or token == "your-replicate-token-here":
        raise RuntimeError("REPLICATE_API_TOKEN is not set in the .env file.")

    log(f"Detecting '{target}' in {image_path}")

    # Replicate SDK requires an open file handle (not raw bytes) for image inputs.
    with open(image_path, "rb") as image_file:
        output = replicate.run(
            GROUNDING_DINO_MODEL,
            input={
                "image": image_file,
                "query": target,
                "box_threshold": box_threshold,
                "text_threshold": text_threshold,
                "show_visualisation": False,
            },
        )

    # output is a dict: {"detections": [...], "result_image": ...}
    raw_detections = []
    if isinstance(output, dict):
        raw_detections = output.get("detections", [])
    elif hasattr(output, "__iter__"):
        # Some Replicate versions stream; collect all
        for chunk in output:
            if isinstance(chunk, dict) and "detections" in chunk:
                raw_detections = chunk["detections"]
                break

    log(f"Raw detections: {raw_detections}")

    detections = []
    for det in raw_detections:
        bbox = det.get("bbox", [])
        # bbox arrives as [x1,y1,x2,y2] integers (xyxy format from the predict.py code)
        if not bbox or len(bbox) < 4:
            continue
        x1, y1, x2, y2 = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2
        conf = det.get("confidence", 0.0)
        label = det.get("label", target)
        log(f"  [{label} {conf:.2f}] bbox ({x1},{y1})→({x2},{y2})  center ({cx},{cy})")
        detections.append({
            "bbox": [x1, y1, x2, y2],
            "center": [cx, cy],
            "label": label,
            "confidence": conf,
        })

    # Sort by confidence descending so the best match comes first
    detections.sort(key=lambda d: d["confidence"], reverse=True)
    return detections


def main():
    if len(sys.argv) < 3:
        print(json.dumps({"error": "Usage: detect_object_grounding.py <image_path> <target>"}))
        sys.exit(1)

    image_path = sys.argv[1]
    target = sys.argv[2]

    try:
        detections = detect_with_grounding_dino(image_path, target)
        print(json.dumps(detections))
    except Exception as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
