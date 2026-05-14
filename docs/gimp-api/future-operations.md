# Future Operations

These notes are useful context for future work, but the executor should not run them until a safe branch is implemented.

## Crop And Rotate

Potential future operations:

- `crop`
- `rotate`

Useful for prompts such as straighten, rotate, crop, trim, or reframe.

Do not emit these operations yet unless the GIMP executor has an allowlisted branch for them.

## Selection And Mask Basics

Potential future operations:

- select by color
- create a layer mask
- apply edits only inside a mask

Useful for prompts such as edit only the text, preserve background, select blue ink, or change one object.

Do not emit selection or mask operations yet unless the executor validates and applies the full sequence safely.

## Removal And Inpainting

Potential future operation: `remove`

Object removal requires selection plus fill or inpainting behavior. The current executor does not implement it. For now, unsupported removal requests should fail clearly instead of producing a fake plan.
