# Gimp.Drawable.mask_bounds

Source: https://developer.gimp.org/api/3.0/libgimp/method.Drawable.mask_bounds.html

#### Declaration

```
gboolean
gimp_drawable_mask_bounds (
  GimpDrawable* drawable,
  gint* x1,
  gint* y1,
  gint* x2,
  gint* y2
)
```

#### Description

Find the bounding box of the current selection in relation to the specified drawable.

This procedure returns whether there is a selection. If there is one, the upper left and lower right-hand corners of its bounding box are returned. Coordinates are relative to the drawable's origin and bounded by the drawable's extents.

The lower right coordinate is not part of the selection. The selected width is `x2 - x1`, and the selected height is `y2 - y1`.

#### Return value

Type: `gboolean`

TRUE if there is a selection.
