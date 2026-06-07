# Gimp.Drawable.edit_fill

Source: https://developer.gimp.org/api/3.0/libgimp/method.Drawable.edit_fill.html

#### Declaration

```
gboolean
gimp_drawable_edit_fill (
  GimpDrawable* drawable,
  GimpFillType fill_type
)
```

#### Description

Fill selected area of drawable.

This procedure fills the specified drawable according to fill mode. This procedure only affects regions within a selection if there is a selection active. If you want to fill the whole drawable, regardless of the selection, use `gimp_drawable_fill()`.

This procedure is affected by context setters such as opacity, paint mode, foreground, background, and pattern.

#### Parameters

`fill_type`

The type of fill.

#### Return value

Type: `gboolean`

TRUE on success.
