"""Shared helpers for OpenAI gpt-image-1.5 /images/edits calls."""
import base64
import io
import os

from openai import OpenAI
from PIL import Image as PILImage

GPT_IMAGE_MODEL = "gpt-image-1.5"

GPT_IMAGE_SIZES = {
    "1024x1024": (1024, 1024),
    "1536x1024": (1536, 1024),
    "1024x1536": (1024, 1536),
}


def pick_target_size(img_w, img_h):
    """Return the closest gpt-image-1.5 output size for the input's aspect."""
    aspect = img_w / img_h
    candidates = [
        ("1024x1024", 1.0),
        ("1536x1024", 1.5),
        ("1024x1536", 1.0 / 1.5),
    ]
    name, _ = min(candidates, key=lambda c: abs(aspect - c[1]))
    return name, GPT_IMAGE_SIZES[name]


def pad_to_aspect(img, target_w, target_h, fill=(255, 255, 255)):
    """Letterbox img onto a target_w x target_h canvas.

    Returns (padded_image, paste_box) where paste_box is (x, y, w, h).
    """
    src_w, src_h = img.size
    src_aspect = src_w / src_h
    tgt_aspect = target_w / target_h

    if src_aspect > tgt_aspect:
        new_w = target_w
        new_h = round(target_w / src_aspect)
    else:
        new_h = target_h
        new_w = round(target_h * src_aspect)

    resized = img.resize((new_w, new_h), PILImage.LANCZOS)
    canvas = PILImage.new("RGB", (target_w, target_h), fill)
    paste_x = (target_w - new_w) // 2
    paste_y = (target_h - new_h) // 2
    canvas.paste(resized, (paste_x, paste_y))
    return canvas, (paste_x, paste_y, new_w, new_h)


def _sam_mask_to_gpt_mask(sam_mask_path, tgt_w, tgt_h, paste_box):
    """Convert a SAM binary mask (white=object) to a GPT-image mask (transparent=edit).

    GPT-image mask convention:
      - Transparent pixels (alpha=0)   → areas GPT should EDIT
      - Opaque pixels    (alpha=255)   → areas GPT should PRESERVE

    SAM mask convention: white=object, black=background.
    We want to edit the object, so: white→transparent, black→opaque.
    """
    paste_x, paste_y, content_w, content_h = paste_box
    sam = PILImage.open(sam_mask_path).convert("L")  # grayscale
    # Scale to content size
    sam_scaled = sam.resize((content_w, content_h), PILImage.NEAREST)
    # Place on padded canvas (black = preserve padded areas)
    canvas = PILImage.new("L", (tgt_w, tgt_h), 0)
    canvas.paste(sam_scaled, (paste_x, paste_y))
    # Invert: SAM white(255)=object → GPT transparent(0)=edit
    #         SAM black(0)=bg      → GPT opaque(255)=preserve
    import numpy as np
    arr = np.array(canvas)
    alpha = (255 - arr).astype("uint8")  # invert
    mask_rgba = PILImage.new("RGBA", (tgt_w, tgt_h), (0, 0, 0, 255))
    mask_rgba.putalpha(PILImage.fromarray(alpha))
    return mask_rgba


def run_gpt_image_edit(image_path, output_path, prompt, log=print, mask_path=None):
    """Run gpt-image-1.5 on an image with padding to preserve aspect ratio.

    mask_path (optional): path to a SAM binary mask PNG (white=object to edit).
      When provided, only the masked region is edited; the rest is preserved exactly.
    """
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set. Add it to the project .env file.")

    client = OpenAI(api_key=api_key)

    src_img = PILImage.open(image_path).convert("RGB")
    src_w, src_h = src_img.size
    log(f"Input size: {src_w}x{src_h} (aspect {src_w/src_h:.3f})")

    size_name, (tgt_w, tgt_h) = pick_target_size(src_w, src_h)
    log(f"Target gpt-image size: {size_name}")

    padded, paste_box = pad_to_aspect(src_img, tgt_w, tgt_h)
    paste_x, paste_y, content_w, content_h = paste_box
    log(f"Padded to {tgt_w}x{tgt_h}; content region {content_w}x{content_h} at ({paste_x},{paste_y})")

    buf = io.BytesIO()
    padded.save(buf, format="PNG")
    buf.seek(0)
    buf.name = "input.png"

    log(f"Calling {GPT_IMAGE_MODEL}...")
    log(f"Prompt: {prompt}")

    call_kwargs = dict(
        model=GPT_IMAGE_MODEL,
        image=buf,
        prompt=prompt,
        size=size_name,
        quality="high",
        input_fidelity="high",
        n=1,
    )

    if mask_path and os.path.exists(mask_path):
        log(f"Using SAM mask: {mask_path}")
        gpt_mask = _sam_mask_to_gpt_mask(mask_path, tgt_w, tgt_h, paste_box)
        mask_buf = io.BytesIO()
        gpt_mask.save(mask_buf, format="PNG")
        mask_buf.seek(0)
        mask_buf.name = "mask.png"
        call_kwargs["mask"] = mask_buf
    else:
        if mask_path:
            log(f"Mask path not found ({mask_path}), proceeding without mask")

    response = client.images.edit(**call_kwargs)

    b64_data = response.data[0].b64_json
    if not b64_data:
        raise RuntimeError("GPT image model returned no image data.")

    result_bytes = base64.b64decode(b64_data)
    result_img = PILImage.open(io.BytesIO(result_bytes)).convert("RGB")
    log(f"API returned image size: {result_img.size}")

    cropped = result_img.crop(
        (paste_x, paste_y, paste_x + content_w, paste_y + content_h)
    )
    final = cropped.resize((src_w, src_h), PILImage.LANCZOS)
    final.save(output_path, "PNG")
    log(f"Saved final {src_w}x{src_h} result to {output_path}")
