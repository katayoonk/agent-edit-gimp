# Gimp.Image.rotate

        Source: https://developer.gimp.org/api/3.0/libgimp/method.Image.rotate.html

        Gimp.Image.rotate

### Method

# GimpImagerotate

#### Declaration[src]

```

```
gboolean
gimp_image_rotate (
 GimpImage* image,
 GimpRotationType rotate_type
)

```

```

#### Description[src]

Rotates the image by the specified degrees.

This procedure rotates the image.

#### Parameters

rotate_type
Type:GimpRotationType

Angle of rotation.

#### Return value

Type:gboolean

TRUEon success.
