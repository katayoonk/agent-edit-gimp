# gegl:gaussian-blur

Source: https://www.gegl.org/operations/gegl-gaussian-blur.html

## Gaussian Blur

Performs an averaging of neighboring pixels with the normal distribution as weighting.

#### Parameters

`std-dev-x`

Standard deviation for the horizontal axis.

Type: double

Default: 1.50

Minimum: 0.00

Maximum: 1500.00

`std-dev-y`

Standard deviation for the vertical axis.

Type: double

Default: 1.50

Minimum: 0.00

Maximum: 1500.00

`filter`

How the gaussian kernel is discretized.

`abyss-policy`

How image edges are handled.

`clip-extent`

Should the output extent be clipped to the input extent.

Default: True
