# Rotate Operations

Supported operation: `rotate`

Use this operation for prompts about rotating the whole image by a right angle.

Supported prompt examples:

- rotate the image 90 degrees clockwise
- rotate the image 90 degrees counterclockwise
- rotate the image 180 degrees
- turn the image upside down

Executor behavior:

- `rotation` must be one of `90_cw`, `90_ccw`, or `180`.
- Use `90_cw` for 90 degrees clockwise.
- Use `90_ccw` for 90 degrees counterclockwise.
- Use `180` for upside-down rotation.
- Do not use this operation for arbitrary small-angle straightening yet.
- Do not use this operation for cropping, recoloring, object removal, or perspective correction.

GIMP procedure used by the executor:

- `Gimp.Image.rotate`

Verification guidance:

- Ask whether the image was rotated in the requested direction.
- Ask whether the entire image content was preserved after rotation.
- For 180-degree prompts, mention upside down or 180 degrees explicitly.
- For clockwise/counterclockwise prompts, mention the direction explicitly.

Plan example:

```json
{
  "op": "rotate",
  "referent": "the image",
  "edit_params": {
    "rotation": "90_cw"
  }
}
```
