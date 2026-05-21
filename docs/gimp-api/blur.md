# Blur Operations

Supported operation: `blur`

Use this operation for prompts such as:

- blur the image
- make it softer
- soften the image
- add a slight blur
- make the background less sharp

Do not use this operation for sharpening, grayscale conversion, recoloring, brightness/contrast changes, object removal, cropping, rotating, adding content, text editing, or precise object selection.

Executor behavior:

- `radius` should be a number from `0.0` to `50.0`.
- Small blur values such as `2.0` to `5.0` are best for normal prompts.
- Use larger values only when the user explicitly asks for a strong blur.
- The current executor applies blur to the selected drawable or whole active layer, not to a segmented object or background-only region.

GIMP/GEGL operation used by the executor:

- `gegl:gaussian-blur`
- Parameters: `std-dev-x`, `std-dev-y`

Verification guidance:

- Ask whether the image became visibly softer or blurred.
- Ask whether the blur strength matches the request without making the image unusable.
- Ask whether the image content and layout were preserved.

Plan example:

```json
{
  "op": "blur",
  "referent": "the image",
  "edit_params": {
    "radius": 3.0
  }
}
```
