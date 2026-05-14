# Recolor Operations

Supported operation: `recolor`

Use this operation for prompts about warmth, coolness, saturation, lightness, or color tone changes.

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

GIMP procedures used by the executor:

- `gimp-drawable-color-balance`
- `gimp-curves-explicit`
- `gimp-drawable-hue-saturation`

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
