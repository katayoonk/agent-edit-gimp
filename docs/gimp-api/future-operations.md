# Future Operations

These notes are useful context for future work, but the executor should not run them until a safe branch is implemented.

Supported operation: `unsupported`

Use `unsupported` when the user asks for an edit that is not covered by `recolor`, `brightness_contrast`, `rotate`, `flip`, `grayscale`, `blur`, `remove_selection`, or `remove_object`.

Unsupported examples:

- resize or crop the image
- add a new object
- crop the image
- rotate by arbitrary non-right angles or straighten the image
- edit only one precise object or region
- replace text
- inpaint missing pixels
- sharpen the image

For unsupported requests, return a reason and supported alternatives instead of pretending the edit can be done.

Verification guidance:

- Do not produce verification questions for unsupported requests.
- The plugin skips execution and critic review when `op` is `unsupported`.

## Crop And Arbitrary Rotation

Potential future operations:

- `crop`
- arbitrary-angle rotate / straighten

Useful for prompts such as straighten, rotate, crop, trim, or reframe.

Do not emit these operations yet unless the GIMP executor has an allowlisted branch for them. Right-angle whole-image rotation is supported by `rotate`.

## Selection And Mask Basics

Potential future operations:

- select by color
- create a layer mask
- apply edits only inside a mask

Useful for prompts such as edit only the text, preserve background, select blue ink, or change one object.

Do not emit selection or mask operations yet unless the executor validates and applies the full sequence safely.

## General Object Removal And Inpainting

Potential future operation: `remove`

General object removal requires object localization plus mask creation or inpainting behavior. The current executor only supports `remove_selection`, where the user manually selects the region in GIMP first. For unselected removal requests, return `unsupported` and ask the user to select the object first.
