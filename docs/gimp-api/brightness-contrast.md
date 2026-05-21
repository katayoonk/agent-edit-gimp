# Brightness And Contrast

Supported operation: `brightness_contrast`

Use this operation for prompts such as:

- brighten the image
- make it darker
- increase contrast
- reduce contrast
- make details pop

Do not use this operation for color changes, object removal, cropping, rotating, adding content, text editing, or precise object selection.

Executor behavior:

- `brightness` should be a number from `-1.0` to `1.0`.
- Positive `brightness` brightens the selected drawable.
- Negative `brightness` darkens the selected drawable.
- `contrast` should be a number from `-1.0` to `1.0`.
- Positive `contrast` increases separation between dark and light areas.
- Negative `contrast` flattens the image.
- Use small values such as `0.1` to `0.3` for normal edits.
- Avoid values near `1.0` unless the user explicitly requests an extreme effect.

GIMP procedure used by the executor:

- `gimp-drawable-brightness-contrast`

Verification guidance:

- Ask whether the requested brightness or contrast change is visible.
- Ask whether the image still looks usable, without severe overexposure or underexposure.
- Ask whether unrelated colors and content were preserved.
- For contrast prompts, mention contrast explicitly in the first question.
- For brightness prompts, mention brighter or darker explicitly in the first question.

Plan example:

```json
{
  "op": "brightness_contrast",
  "referent": "the image",
  "edit_params": {
    "brightness": 0.2,
    "contrast": 0.1
  }
}
```
