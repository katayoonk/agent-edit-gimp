# AI Object Removal

Supported operation: `remove_object`

Use this operation when the user asks to remove a named object from the image without manually selecting it.

Supported prompt examples:

- remove the cup
- delete the person on the left
- erase the red car
- remove the bottle from the table
- take out the logo

Do not use this operation for selection-based removal, global color changes, brightness, contrast, blur, or rotation. For those, use the appropriate dedicated operation.

Executor behavior:

- `target` is a short text description of the object to remove, such as "cup", "person", or "red car".
- `fill_prompt` is a short description of the background to fill with, such as "clean table surface" or "plain white wall". Defaults to "clean background" if omitted.
- The executor exports the current image, calls a Replicate AI pipeline that detects and segments the target, then inpaints the region.
- The result is loaded back as a new layer in GIMP.
- This operation uses external AI models and may take 10-30 seconds.

External models used:

- Grounded SAM 2 (detection + segmentation): `idea-research/grounded-sam-2`
- Stable Diffusion inpainting: `stability-ai/stable-diffusion-inpainting`

Verification guidance:

- Ask whether the named object is no longer visible in the edited image.
- Ask whether the surrounding area looks natural and consistent with the rest of the image.
- Ask whether other parts of the image were preserved.

Plan example:

```json
{
  "op": "remove_object",
  "referent": "the cup",
  "edit_params": {
    "target": "cup",
    "fill_prompt": "clean table surface"
  }
}
```
