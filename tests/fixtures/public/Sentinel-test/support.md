# Coverage correction before running on images

The original [plan](plan.md) required the pixel counts of both optical rules to remain identical to those in the previous study. The input check stopped before any Sentinel-2 network run. On that footprint the red channel was zero at 15 pixels in BOL_1417 and two in BOL_534. Zero is the declared missing value. The spectral indices do not use red.

Use the joint footprint for all three methods. Intersect the original optical and reference validity mask with finite positive R, G, B and NIR support. Repeat the 50% coverage check and recompute each metric on this footprint. Preserve the prior scorecard unchanged. Require exactly the 17 exclusions above. Stop on any further difference. This correction uses input availability alone.

A dry run on all-zero arrays confirmed the network accepts the original image shapes directly. Use no padding or resizing.
