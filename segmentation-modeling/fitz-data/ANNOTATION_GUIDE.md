# Annotation guide: organoid, rosette, infold

**Status: draft.** The definitions below are standard neuroepithelial morphology. The example images are *candidates* picked by looking at previews; none has been confirmed by a domain expert. Confirm them with the mentor (pilot, below) before annotating at scale.

## Purpose
Segment structures that indicate neuroepithelial development, so their count/area relative to the organoid can be used as a readout of development. Classes:

| Class | Hotkey | Draw |
|---|---|---|
| `organoid` | 1 | Outer boundary of each organoid |
| `rosette` | 2 | Radial arrangement of cells around a central lumen |
| `infold` | 3 | Inward fold/cleft of the epithelium |

## Pilot first
1. Annotate ~10 images spanning early/mid/late days and different protocols.
2. Review them with the mentor: is each rosette/infold call right? Is each structure resolvable in brightfield at this magnification?
3. Revise this guide. If neither structure is reliably visible, higher-magnification or fluorescence imaging is needed, and only `organoid` is worth annotating now.

## Class definitions and decision rules

### `organoid`
- One polygon per organoid, tight to the outer edge, including the thin dark rim if present.
- Partially cut-off at the image edge: annotate the visible part.
- Overlapping or touching organoids: trace each visible boundary; do not annotate a clump as one organoid.
- Skip organoids that are badly out of focus, and loose debris or dark cell clumps attached to an organoid (exclude the clump from the polygon).
- Never include the scale bar or text.

### `rosette`
- Cells arranged radially around a small central lumen or dark centre, seen as a ring/doughnut or a star-like convergence of cell columns.
- Draw around the whole ring including the lumen.
- Rosettes sit inside an `organoid` polygon (overlap is expected).
- A thick radial rim around the whole organoid is **not** a rosette (see below).

### `infold`
- A fold or cleft where the epithelium turns inward: a curved dark line or slit running into the organoid from its surface, or a notch in the outline that continues inward.
- Draw the fold region as a thin polygon along the fold and its walls.
- A shallow dent in the outline with no inward continuation is not an infold.

### Look-alikes (do not label as rosette/infold)
| Look-alike | Why not | What to do |
|---|---|---|
| Thick radial rim around the whole organoid | Organoid-wide layer, no lumen | Annotate as `organoid` only |
| Dark opaque core | Necrosis or optical density, hides structure | Do not annotate what cannot be seen |
| Large smooth-walled cavity (cyst) | Single big lumen, no radial cells | `organoid` only |
| Bud/protrusion on the outline | Outward, not inward | `organoid` only; note it for review |
| Attached debris or cell clumps | Not part of the epithelium | Exclude |

## Conventions
- Coordinates are saved in the original image's pixel space, so zoom in freely.
- Use enough vertices to follow the shape, but not more than needed. Zoom in for small structures.
- Overlapping polygons of different classes are allowed.
- Use the brightness/contrast sliders to see into dark cores. They don't change the saved data.
- **Mark every image you inspect as *Reviewed* (R)**, including ones with nothing to annotate. Unreviewed images are treated as unlabelled, reviewed-but-empty images as negatives. The export only includes reviewed images.
- When unsure whether something is a rosette or infold, don't draw it, and write the filename in a notes list for the mentor review. Do not guess: uncertain labels become noise in the ground truth.

## Choosing images (~50-100)
- Stratify by day band (early EB: D2-6, mid: D7-15, late: D16+), protocol (Pasca, Lancaster, Cleber, KOLF batch) and cell line.
- Take at most one image per slide-day cluster. Neighbouring days of one slide are near-duplicates.
- Include the `Failed` slides (s027, s028) as negatives.
- When training later, split train/validation by slide (`sNNN`), not by image.
- Images 3protocols_* are PowerPoint screenshots with a burned-in "1000 um" bar. `KOLF-022026-batch` images are colour, with a "530 um" bar and a black circular mask.

## Examples
Thumbnails are in `assets/guide_images/` (downscaled copies; the originals are under `data/images/`). "Candidate" means a plausible instance seen by eye, not an expert-confirmed one. Scale bar in the 3protocols images is 1000 um.

### Candidate `rosette` / `infold` structure
Best candidates found so far. Both are ambiguous without expert review.

**`3protocols_s075_..._Day24.tif`** (translucent organoids with internal structure; the only image where I saw this much internal detail)

![s075 Day24](assets/guide_images/s075_d24.jpg)

Close-up, upper right: a dark irregular patch in the centre (possible rosette or lumen) and a thin dark curved slit to its right (possible `infold`). It could also be optical density.

![s075 Day24 crop](assets/guide_images/s075_d24_crop_upper_right.jpg)

Close-up, upper left: more convoluted dark internal structure.

![s075 Day24 crop](assets/guide_images/s075_d24_crop_upper_left.jpg)

**`3protocols_s066_..._Day16.tif`** (thin-rimmed, translucent organoids; note the dark attached clumps, which must be excluded from the `organoid` polygon)

![s066 Day16](assets/guide_images/s066_d16.jpg)

Close-up, lower left: a curved arc inside the upper-left of the core that may be an `infold`.

![s066 Day16 crop](assets/guide_images/s066_d16_crop_lower_left.jpg)

**`3protocols_s121_..._Day22.png`**: faint concentric ring texture inside several organoids (centre and right). Very low contrast, ambiguous.

![s121 Day22](assets/guide_images/s121_d22.jpg)

### Look-alike: radial rim, not a rosette
**`3protocols_s123_..._Day16.png`**: thick fibrous rim around a dark core. This rim spans the whole organoid and has no lumen. Annotate as `organoid` only.

![s123 Day16](assets/guide_images/s123_d16.jpg)

### Buds / protrusions and irregular outlines (outward, not infolds)
**`3protocols_s029_..._Day17.png`**: angular, teardrop-shaped organoids with pale fluffy outgrowths at the edges. `organoid` only.

![s029 Day17](assets/guide_images/s029_d17.jpg)

**`KOLF022026_NE-expansion_NDC_D11.png`** (colour image): peanut-shaped organoid at the bottom, possibly early budding. Ambiguous.

![KOLF NE D11](assets/guide_images/kolf_ne_d11.jpg)

### Negatives (`organoid` only; mark Reviewed)
Round, opaque, no visible internal structure. `s125` was suggested earlier as infold-like, but at full view I see only opaque round organoids, so it is a negative here.

| | |
|---|---|
| `s079_..._Day17.tif` ![](assets/guide_images/s079_d17.jpg) | `s113_..._Day21.tif` ![](assets/guide_images/s113_d21.jpg) |
| `s125_..._Day28.png` ![](assets/guide_images/s125_d28.jpg) | `s026_..._Day2.png` (early EBs) ![](assets/guide_images/s026_d2.jpg) |
| `KOLF022026_EB-NI_NDC_D4.png` (colour) ![](assets/guide_images/kolf_eb_d4.jpg) | `s027_..._Failed-Q_Day10.png` (failed protocol) ![](assets/guide_images/s027_d10.jpg) |

### Hard cases
**`s050_..._Day17.png`**: blur, overlapping organoids, scale bar over an organoid.

![s050 Day17](assets/guide_images/s050_d17.jpg)

**`KOLF022026_NE-NM_NDC_D19.png`**: overlapping semi-transparent organoids.

![KOLF NE-NM D19](assets/guide_images/kolf_nenm_d19.jpg)

**`s054_..._Day38.png`**: one huge opaque organoid; nothing visible to annotate inside.

![s054 Day38](assets/guide_images/s054_d38.jpg)

After the mentor review, replace the candidate captions above with confirmed labels.
