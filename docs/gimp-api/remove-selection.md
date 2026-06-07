# Selection-Based Removal

Supported operation: `remove_selection`

Use this operation only when the user has already selected the object or region in GIMP and the prompt clearly refers to that selection.

Supported prompt examples:

- remove the selected object
- delete the selected area
- fill the current selection
- remove what I selected

Do not use this operation when the prompt asks to remove an unselected named object, such as "remove the cup" or "remove the person". For those prompts, return `unsupported` and tell the user to select the object in GIMP first.

Executor behavior:

- `fill` should be one of `background`, `foreground`, `white`, or `transparent`.
- Default to `background` for normal object-removal prompts.
- The executor first checks that the selected drawable has a non-empty selection.
- The executor fills only the selected region using GIMP's current context and does not perform content-aware inpainting.
- This is best for simple backgrounds or masks where a flat fill is acceptable.

GIMP procedures used by the executor:

- `gimp-drawable-mask-bounds`
- `gimp-drawable-edit-fill`

Verification guidance:

- Ask whether the selected region/object was removed or covered.
- Ask whether only the selected area changed.
- Ask whether the fill looks acceptable for the requested removal.

Plan example:

```json
{
  "op": "remove_selection",
  "referent": "the selected object",
  "edit_params": {
    "fill": "background"
  }
}
```
