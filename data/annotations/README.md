# Reviewing Channel Islands wakes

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
