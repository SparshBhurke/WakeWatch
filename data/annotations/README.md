# Reviewing Channel Islands wakes

## Expanded 2022–2024 review

The [v2 manifest](channel-v2.json) and [annotations](channel-v2.xml) are a separate corpus. Each manifest row links a unique 512 × 512 image to its source RTC scene, orbit, crop offset, target coordinates, 10 m affine transform and UTC date split. The 309 retained images cover 144 acquisitions on 87 dates. Of 362 inspected windows, 60 contain proposed wakes, 249 were judged negative and [53 uncertain windows](channel-v2-excluded.json) were excluded completely. An excluded entry gives the scene-window key and the column and row offset within the downloaded block.

The review used contrast-stretched, lightly smoothed VV radar contact sheets and enlarged views. The assistant traced visible axes with widths estimated visually, then buffered each polyline to make a polygon. The traces approximate visible extent and thickness. The class `turbulent_scar` serves as a central-trail label for either bright or dark signatures. `kelvin_arm` marks a proposed diverging arm. The 62 central traces and two arm traces merge into a binary target. Components can touch, and one chip can contain several signatures. The corpus contains no separate hull labels. Some traces may be confused with wind bands, internal waves, radar sidelobes or slicks. Independent analyst review remains outstanding.

Run `python -m src.channel` to reconstruct the data. Full-resolution grayscale previews for CVAT are under `WAKE_CACHE/survey/chips` (by default `data/raw/survey/chips`). Load the PNGs with their original names. Confirm geometry against VV/VH and mark ambiguous regions before any human-reviewed release. Keep the existing day assignments and version changed labels separately. A new evaluation cohort is needed after using test images for label refinement.

## Original pilot and CVAT workflow

The included [pilot XML](pilot.xml) is a small provisional set of CVAT-format annotations made by inspecting the radar previews. It includes two proposed wakes and 14 sampled backgrounds. The image-level `reviewed` tag means the image was considered for labeling. It does not imply independent verification.

1. Run the local preparation steps in the [project README](../../README.md). In CVAT create an image task at original resolution using only the 512 × 512 PNGs from `data/processed`. Keep the `tileID_row_column.png` names and coordinate system. Map previews have a different projection.
2. Configure the five labels below. Inspect the original and filtered VV when available. Hide the AIS layer and predictions during initial interpretation to avoid cueing the reviewer.
3. Trace only visible disturbances. Mark uncertain regions even on a mostly empty patch. Leave confirmed open water and identified lookalikes as background. Tag the frame `reviewed` after inspecting it, including explicitly checked negatives.
4. Export **CVAT for images 1.1**. Unpack the XML and use `python -m src.dataset --cvat path/to/annotations.xml`. The script ignores untagged frames, retrieves the corresponding NPZ and JSON, and writes masks under `data/training/local` and a new local index. Import a combined XML for the full desired set.
5. Keep overlapping chips and all passes on the same UTC day in the same split. Recheck at least 10% in a later blind session, record agreement on wake presence and pixel Dice, and reconcile disagreements before freezing an independent test set.

| CVAT label | Tool | Guidance |
| --- | --- | --- |
| `turbulent_scar` | Polygon | Trace the elongated central disturbance. Stop where contrast becomes ambiguous. |
| `kelvin_arm` | Polygon | Trace each visible diverging arm separately. Leave undisturbed water between arms empty. |
| `vessel` | Box or polygon | Bound a compact bright return. Keep it separate from the wake, including when displaced along the flight direction. |
| `uncertain` | Polygon | Mark low contrast, ambiguous structures and unresolved overlaps. Avoid overlapping a vessel box. |
| `reviewed` | Image tag | Include the image in the local dataset. |

The component mask retains scar 1, arm 2, hull 3 and uncertain 255. Binary targets combine scar and arm as 1. Uncertain and invalid pixels receive 255 and are ignored. Hull and background receive 0. Add challenging negatives across acquisition dates, both orbit directions and a range of sea states. Distinguish bands of internal waves, wind streaks, slicks and shoreline artifacts from disturbances with a credible origin. Keep a log of ambiguous examples for adjudication.
