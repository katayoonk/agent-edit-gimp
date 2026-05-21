# Grayscale Operations

Supported operation: `grayscale`

Use this operation for prompts such as:

- make the image black and white
- convert the image to grayscale
- remove the colors
- desaturate the image

Do not use this operation for blur, sharpening, brightness/contrast changes, object removal, cropping, rotating, adding content, text editing, or precise object selection.

Executor behavior:

- This operation has no required parameters.
- The executor desaturates the selected drawable using a luminance-based grayscale mode.
- Use `brightness_contrast` as a second step if the prompt also asks for stronger contrast after grayscale conversion.

GIMP procedure used by the executor:

- `gimp-drawable-desaturate`

Verification guidance:

- Ask whether the image became black and white or grayscale.
- Ask whether the image content is still clear and preserved.
- Ask whether unrelated geometry, text, and layout were preserved.

Plan example:

```json
{
  "op": "grayscale",
  "referent": "the image",
  "edit_params": {}
}
```
