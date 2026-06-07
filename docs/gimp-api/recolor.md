# Recolor Operations

Supported operation: `recolor`

Use this operation for prompts about warmth, coolness, saturation, lightness, color tone changes, and selective object recoloring.

Supported prompt examples:

- make the image warmer
- make the image cooler
- increase saturation
- decrease saturation
- make the image slightly brighter using lightness
- make the colors more vivid
- make the carpet blue
- change the sofa to green
- make the wall red

Executor behavior:

- Recolor is applied via OpenAI `gpt-image-1.5` using a natural-language prompt built from the edit params below.
- For global edits, omit `target` and `target_color`; use hue/saturation/lightness params.
- For selective object recolor (e.g. "make the carpet blue"), set:
  - `edit_params.target` — short noun phrase for the object or region (e.g. "carpet", "sofa", "wall")
  - `edit_params.target_color` — requested color (e.g. "blue", "green", "red")
- Selective recolor does not require GIMP selection or mask tools — gpt-image-1.5 identifies the object from the text description.
- `hue_shift` is interpreted as warmth/coolness strength, not literal hue rotation.
- Positive `hue_shift` adds red/yellow warmth.
- Negative `hue_shift` adds blue/cyan coolness.
- Good warmth range: `20` to `60`.
- Good coolness range: `-20` to `-60`.
- If the critic says the white background changed color, reduce the absolute `hue_shift` and keep saturation/lightness at `0.0`.
- `saturation_change` adjusts color intensity.
- `lightness_change` brightens or darkens through hue/saturation.
- `red_adjustment` and `yellow_adjustment` are extra warmth controls.
- Do not use this operation for object removal, cropping, rotating, or adding content.

GIMP procedures used by the executor:

- OpenAI `gpt-image-1.5` via `/v1/images/edits`

Verification guidance:

- Ask whether the requested color/tone change is visible.
- For selective recolor, ask whether only the named object changed color and other areas were preserved.
- Ask whether white or near-white background areas stayed visually neutral.
- Ask whether unrelated image content was preserved.
- If the request was warmer/cooler, the first question should mention warmer/cooler tones explicitly.
- If saturation or lightness was requested, the first question should mention saturation or lightness explicitly.

Plan example (global):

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

Plan example (selective):

```json
{
  "op": "recolor",
  "referent": "the carpet",
  "edit_params": {
    "target": "carpet",
    "target_color": "blue",
    "hue_shift": 0.0,
    "saturation_change": 0.0,
    "lightness_change": 0.0,
    "red_adjustment": 0.0,
    "yellow_adjustment": 0.0
  }
}
```
