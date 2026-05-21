# Calling Filters From Plug-Ins

Source: https://developer.gimp.org/resource/writing-a-plug-in/tutorial-gegl-ops/

GIMP 3 filters are GEGL operations. In Python, varargs functions such as `gimp_drawable_append_new_filter()` are not directly available through introspection, so plug-ins should create a `Gimp.DrawableFilter`, set properties on its config, update it, then append or merge it.

Python pattern:

```python
filter = Gimp.DrawableFilter.new(drawable, "zemarmot:hello-world-meta", "Hello World")
filter.set_blend_mode(Gimp.LayerMode.REPLACE)
filter.set_opacity(1.0)
config = filter.get_config()
config.set_property("text", "Hello World!")
filter.update()
drawable.append_filter(filter)
```

For destructive edits, create the filter, configure it, update it, then merge it into the drawable with `Gimp.Drawable.merge_filter`.
