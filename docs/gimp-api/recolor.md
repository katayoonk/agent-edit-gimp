# Recolor Operations

Supported operation: `recolor`

Use this operation for prompts about warmth, coolness, saturation, lightness, or color tone changes.

Supported prompt examples:

- make the image warmer
- make the image cooler
- increase saturation
- decrease saturation
- make the image slightly brighter using lightness
- make the colors more vivid

Executor behavior:

- `hue_shift` is interpreted as warmth/coolness strength, not literal hue rotation.
- Positive `hue_shift` adds red/yellow warmth.
- Negative `hue_shift` adds blue/cyan coolness.
- Good warmth range: `20` to `60`.
- Good coolness range: `-20` to `-60`.
- If the critic says the white background changed color, reduce the absolute `hue_shift` and keep saturation/lightness at `0.0`.
- `saturation_change` adjusts color intensity.
- `lightness_change` brightens or darkens through hue/saturation.
- `red_adjustment` and `yellow_adjustment` are extra warmth controls.
- Do not use this operation for object removal, cropping, rotating, adding content, text editing, or precise object selection.

GIMP procedures used by the executor:

- `gimp-drawable-color-balance`
- `gimp-curves-explicit`
- `gimp-drawable-hue-saturation`

Verification guidance:

- Ask whether the requested color/tone change is visible.
- Ask whether white or near-white background areas stayed visually neutral.
- Ask whether unrelated image content was preserved.
- If the request was warmer/cooler, the first question should mention warmer/cooler tones explicitly.
- If saturation or lightness was requested, the first question should mention saturation or lightness explicitly.

Plan example:

```json
{
  "op": "recolor",
  "referent": "the image",
  "edit_params": {
    "hue_shift": -30.0,
    "saturation_change": 0.0,
    "lightness_change": 0.0,
    "red_adjustment": 0.0,
    "yellow_adjustment": 0.0
  }
}
```
