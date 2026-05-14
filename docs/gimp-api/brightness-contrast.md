# Brightness And Contrast

Supported operation: `brightness_contrast`

Use this operation for prompts such as:

- brighten the image
- make it darker
- increase contrast
- reduce contrast
- make details pop

Executor behavior:

- `brightness` should be a number from `-100.0` to `100.0`.
- Positive `brightness` brightens the selected drawable.
- Negative `brightness` darkens the selected drawable.
- `contrast` should be a number from `-100.0` to `100.0`.
- Positive `contrast` increases separation between dark and light areas.
- Negative `contrast` flattens the image.

GIMP procedure used by the executor:

- `gimp-drawable-brightness-contrast`

Plan example:

```json
{
  "op": "brightness_contrast",
  "referent": "the image",
  "edit_params": {
    "brightness": 20.0,
    "contrast": 10.0
  }
}
```
