# WakeWatch technical report

This report describes the original release. See the [2022–2024 follow-up](channel-v2/README.md) for a larger local benchmark and paired evaluation of the fine-tuned checkpoint.

**Channel Islands National Marine Sanctuary and Santa Barbara Channel · 2024 archived observations**

The web pipeline completed a live segmentation request on historical radar data and returned a plausible AIS association. The detector missed both accuracy targets. The local labels are too sparse for a defensible estimate of false dark-vessel alerts. The published catalog therefore leaves the dark-candidate gate closed. Six wake hypotheses remain available for visual review, including several weak or ambiguous cases.

[Project website](https://wakewatch-sar.onrender.com/) · [Live map](https://wakewatch-sar.onrender.com/dashboard) · [Walkthrough](WakeWatch.mp4) · [Example GeoJSON](example.geojson) · [Model card](MODEL_CARD.md) · [Reproduction instructions](../README.md)

## What the observations cover

The [2024 manifest](../data/manifest-2024.json) contains 51 dual-polarization Sentinel-1 IW RTC records near 34.1033° N, 119.4800° W. The count depends on the product, footprint filter and catalog. It measures available images, with no guarantee of visible wakes. The [20 demonstration windows](../data/demo/tiles.json) cover ten acquisitions on eight dates. They include fixed locations and locations selected near AIS traffic, so their hit rates cannot be extrapolated to the sanctuary.

Earth Engine access was unavailable for this run. The implemented alternative uses [Microsoft Planetary Computer Sentinel-1 RTC](https://planetarycomputer.microsoft.com/dataset/sentinel-1-rtc) derived from GRD. Read VV and VH gamma naught as linear power, convert once to dB and preserve the source affine transform in UTM zone 11N. The separate Earth Engine exporter delivers sigma naught. Those products require separate calibration. The December match belongs to the ascending acquisition around 01:59 UTC on December 21. The planned 14:00 UTC acquisition was unavailable in this RTC selection.

The study area extends beyond the protected boundary to collect examples along the shipping corridor. The point-in-polygon query uses the estimated origin and the [NOAA sanctuary geometry](../data/demo/sanctuary.geojson). A 300 m band on either side marks boundary uncertainty. A crossing by itself says nothing about the legality of vessel activity.

The [read-only AIS database](../data/demo/ais.db) holds 8,676 observations over five dates. Offline filtering preserves string MMSIs, checks coordinates and reported speed, removes duplicates and conflicting simultaneous positions, and writes small acquisition windows from NOAA daily CSVs. The July 18, August 11, September 4, November 27 and December 21 extracts yielded regional bracketing tracks for 17 of 20 tiles. Three fixed-location controls lack corresponding track windows. Regional availability alone cannot establish local reception.

## Preparing training data

Each 896 × 896 input covers 8.96 km per side at 10 m pixel spacing. The actual IW GRD resolving power is coarser, approximately 20 × 22 m. The pipeline excludes invalid returns and land using a 200 m buffered GSHHG coastline, then applies a 3 × 3 Lee filter to linear VV power. The model receives original VV, filtered VV and original VH. Only training pixels determine percentile limits. The 512 × 512 patches use a stride of 384 pixels. All chips from one UTC date stay together.

The [UEIKAP](https://doi.org/10.5281/zenodo.18391027) archive supplied 515 labeled public chips. Class 1 wake polygons are rasterized separately from class 0 hulls. The public images used for learning were false-colour PNGs. The blue and green channels were standardized in log space, then scaled to approximate the contrast ranges of VV and VH. This does not recover calibrated radar backscatter. The mismatch with physical gamma naught is a likely contributor to poor local transfer. The public chips also concentrate on visible wakes. They provide limited exposure to empty ocean.

| Sample | Train | Validation | Test |
| --- | ---: | ---: | ---: |
| Public images | 351 | 86 on April 1 | 78 on March 13 |
| Local UTC dates | 6 | 1 | 1 |
| Provisional local chips | 12 | 1 | 3 |
| Local chips with traced wakes | 1 | 0 | 1 |

The [local annotations](../data/annotations/pilot.xml) retain scar, Kelvin arm, vessel and uncertain regions. The two proposed positives and 14 backgrounds fall well short of the planned 60–100 positives and 150–250 negatives. The feasibility gate of 15 credible local wakes remains unmet. The annotations have not undergone a second-reader review. Neither model outputs nor nearby AIS tracks were adopted as gold-standard labels.

## Segmentation experiment

A ResNet34 U-Net trained locally on an RTX 4060 for 25 epochs with AdamW, mixed precision and equally weighted Dice and focal losses. Augmentation included right-angle rotations, flips, translations, intensity variation and multiplicative noise. The best [public validation result](training.json) was Dice 0.554 at epoch 19 and threshold 0.20. A [three-epoch pilot fine-tune](pilot.json) with 48 replay examples per epoch peaked at 0.499 on a slightly different validation pool containing one additional local negative. This does not establish a local gain. The deployed release retains the public checkpoint.

The following metrics pool valid test pixels. Average precision uses a 1,001-bin score histogram. Event matching pairs 8-connected components one to one with a minimum IoU of 0.25. Predicted components smaller than 45 pixels are excluded from event scoring. These are chip-level diagnostics before the full-tile geometry checks.

| Test | IoU | Dice | Precision | Recall | Average precision |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Public test](evaluation.json), 78 chips | 0.284 | 0.442 | 0.382 | 0.524 | 0.429 |
| [Local test](channel.json), 3 chips | 0 | 0 | 0 | 0 | 0.004 |

The public test produced 41 matched components from 126 predictions and 90 references. Event precision was 0.325, recall 0.456 and F1 0.380. Substituting unfiltered VV for the Lee channel at inference reduced Dice to 0.365. A Canny and probabilistic Hough baseline scored 0.063. The channel substitution measures sensitivity of this checkpoint, without retraining an ablated model.

The three local test chips came from one ascending pass on December 21. Twelve predicted components missed the single provisional label. The two reviewed negative chips contained nine false events over 52.4288 km² of valid exposure, or **17.17 per 100 km²** before the geometry filters. This small denominator does not support a regional rate. Public orbit metadata is unspecified in this import. Separate date and orbit rows are in the metric files, but independent orbit comparisons require more data. The project thresholds of Dice 0.60 and event precision 0.75 were missed.

## From masks to measurements

The inference service blends overlapping probabilities, closes small gaps and checks component size and elongation. A principal axis and skeleton Hough segments are compared with Radon support in VV contrast. Where two candidate arms exist, the fitter favors a pair close to the classical 38.94° full opening angle. The mask supplies the polygon. Cross-track medians at 100 m intervals approximate centerline curvature. Short, disconnected or cropped wakes can be underestimated.

A compact bright return near one end provides directional evidence. When the intersection is well conditioned, an approximate orbit azimuth through that return intersects the wake axis to account for possible SAR displacement. This is a geometric heuristic. It lacks a precise velocity-dependent Doppler correction. The service measures in UTM and publishes WGS84 longitude and latitude. A score is the mean predicted probability within the retained component, without confidence calibration.

The [measurement check](measurement.json) compares the long side of each manually traced scar's minimum bounding rectangle with the overlapping **full-tile** predicted centerline and axis. The shapes and length definitions differ. Coverage is the fraction of the traced scar intersected by the selected prediction. These two observations are diagnostic only.

| Date and role | Traced span | Model length | Axis difference | Scar covered |
| --- | ---: | ---: | ---: | ---: |
| August 11, local train group | 4,451 m | 3,977 m | 20.2° | 26.1% |
| December 21, local test group | 1,830 m | 363 m | 14.1° | 13.0% |

A partial overlap on the December mosaic is consistent with a zero Dice score on one independently predicted chip. Overlap blending gives the model additional views of the same area. The measurement check also uses original scar outlines, while chip metrics mask uncertain pixels. There are too few manual arm pairs for a Kelvin opening-angle error estimate.

## Speed and size

The speed screen requires at least three consistent detrended intensity profiles, three visible cycles, at least five samples per cycle, a dominant FFT peak, autocorrelation support and sufficient ETOPO depth. The deep-water transverse model uses speed in knots equal to 1.94384 × √(9.81 λ / 2π), with wavelength λ in meters. A 60 m synthetic wave yields 18.8 kn. None of the six real hypotheses passed, giving **0/6 speed coverage** and no estimable MAE. Reported AIS speed over ground has a different physical meaning and never fills the wake-speed field.

The [size experiment](size.json) used 376 public examples from 332 distinct MMSIs. Filters required a single annotated hull and wake, consistent length fields, a plausible geographic association and an AIS identifier matching the image. Classes were below 50 m, 50–150 m inclusive and above 150 m. Five-fold cross-validation held vessel identities apart. The majority baseline scored 0.250 macro-F1. A random forest on annotated wake span and width scored 0.368. Adding hand-labeled hull extent raised the score to 0.640. The offline wake model cleared the majority baseline, but the features came from human annotations. Automated local geometry has not been validated for this use. The deployed size and confidence fields remain null.

## AIS association and missing-track test

Acquisition time and incidence angle are interpolated at the tile center from the source GRD geolocation grid. The matcher searches within five minutes on either side. It interpolates bracketing records without extrapolation, rejects jumps and gaps above five minutes and measures distances in a local tangent-plane approximation. The one-to-one Hungarian assignment combines distance, bracketing gap and course disagreement, with dummy unmatched options. A match requires an unambiguous reliable origin within 300 m, gap ≤180 s and course difference ≤30° when available. Weaker evidence within 1 km produces an ambiguous result.

The [catalog audit](associations.json) found six retained hypotheses across five tiles. Two had compatible AIS tracks, three were ambiguous and one had insufficient data. The August 11 association was 201 m away with 25.6° course disagreement, outside the sanctuary. The December 21 association was 122 m away with 10.5° disagreement, inside the sanctuary. Its wake score was only 0.465. These associations lack independent vessel identification.

Each of those two tracks was then removed in a separate replay. Neither case was reassigned to another ship. Both changed to insufficient data. The simulated outcomes are separate from the original six. They cannot establish dark-vessel sensitivity or a false-flag rate. The gate requires two continuously reporting tracks within 15 km, observations on two other dates nearby, a reliable origin inside the reserve away from the boundary, no plausible match, a score of at least 0.80 and explicit local validation. No catalog tile has passed local validation. Synthetic tests cover both suppression and the positive review branch.

## Deployment checks and limits

The map uses Leaflet with reprojected previews and a contextual chart. Render serves FastAPI and performs matching in one process. The Gradio ZeroGPU Space processes only selected tiles and returns GeoJSON. A live browser run completed the August prediction and export. Saved runs remain labeled during quota or startup delays. The maximum sampled Render memory during the checks was 53,907,456 bytes, about 51.4 MiB. This is a sampled observation with a single active inference job, without a concurrent load test.

A separate Python 3.11 environment passed 20 automated tests. Coverage includes projection round trips, mask alignment, interpolation, one-to-one assignment, evidence gates, release checksums, date leakage, duplicate submissions, invalid input, timeouts, malformed responses and quota failures. The published weights and August tile also reproduced a 3,977 m hypothesis and a 201 m association on CPU. Automated tests validate the implementation, independently of scientific performance.

The main risk remains **wake visibility bias**. Vessel speed, radar geometry, water depth and sea state affect whether a wake is observable. Wind streaks, internal waves, slicks and land edges can pass line filters. A stronger study needs matched radiometry across training and deployment, additional blinded local annotations across both orbits, adjudicated vessel associations and calibrated coverage checks during reception outages. Keep the candidate gate closed until a separate local evaluation supports it.

Data sources and attribution are listed in the [project README](../README.md#data-and-credits).
