# Gimp.Drawable.curves_explicit

        Source: https://developer.gimp.org/api/3.0/libgimp/method.Drawable.curves_explicit.html

        Gimp.Drawable.curves_explicit

### Method

# GimpDrawablecurves_explicit

deprecated: 3.2since: 2.10

#### Declaration[src]

```

```
gboolean
gimp_drawable_curves_explicit (
 GimpDrawable* drawable,
 GimpHistogramChannel channel,
 gsize num_values,
 const gdouble* values
)

```

```

#### Description[src]

Modifies the intensity curve(s) for specified drawable.

Modifies the intensity mapping for one channel in the specified drawable. The channel can be either an intensity component, or the value. The ‘values’ parameter is an array of doubles which explicitly defines how each pixel value in the drawable will be modified. Use thegimp_drawable_curves_spline()function to modify intensity levels with Catmull Rom splines.

Available since: 2.10

Deprecated since: 3.2

Use filter “gimp:curves” instead.

#### Parameters

channel
Type:GimpHistogramChannel

The channel to modify.

num_values
Type:gsize

The number of values in the new curve.

values
Type:An array ofdouble

The explicit curve.

The length of the array is specified in thenum_valuesargument.
The data is owned by the caller of the function.

#### Return value

Type:gboolean

TRUEon success.
