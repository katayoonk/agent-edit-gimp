# Flip Operations

Supported operation: `flip`

Use this operation for prompts about mirroring or flipping the whole image.

Supported prompt examples:

- flip the image horizontally
- flip the image vertically
- mirror the image left to right
- flip the image upside down vertically

Executor behavior:

- `axis` must be one of `horizontal` or `vertical`.
- Use `horizontal` for left-right mirroring.
- Use `vertical` for top-bottom flipping.
- Do not use this operation for rotation, cropping, recoloring, or object removal.

GIMP procedure used by the executor:

- `Gimp.Image.flip`

Verification guidance:

- Ask whether the image was flipped along the requested axis.
- Ask whether the entire image content was preserved after the flip.
- For mirror prompts, mention left-right or horizontal mirroring explicitly.
- For vertical prompts, mention top-bottom or vertical flipping explicitly.

Plan example:

```json
{
  "op": "flip",
  "referent": "the image",
  "edit_params": {
    "axis": "horizontal"
  }
}
```
