# Channel Islands wake segmentation · 2022–2024

**The local fine-tune improved segmentation, but missed both project targets.** On 62 held-out radar crops from 18 dates, the validation-selected configuration scored **0.297 Dice** against 0.60 and **0.240 event precision** against 0.75. It matched six of 13 reference components. Nineteen of 25 predicted events did not match a reference at the prespecified IoU. The original release remains deployed.

[Protocol and reproduction](METHODS.md) · [Reviewed labels](../../data/annotations/channel-v2.xml) · [Notebook](../../notebooks/05_channel_islands_2022_2024.ipynb) · [Paired test results](test.json) · [Selected settings on test](review.json)

## What changed

The survey considered 169 historical Sentinel-1 RTC acquisitions. A visual review of 362 candidate windows retained 309 crops on 87 dates, including 60 wake-positive crops and 249 hard negatives. The other 53 were ambiguous. These are assistant-generated provisional traces, with no independent verification. The sample overrepresents bright targets in the Santa Barbara Channel. The baseline below is the public model evaluated on this new local cohort. Its earlier score on the UEIKAP dataset describes a different population.

Training initialized the U-Net from the release, adjusted contrast per crop, balanced wake examples with challenging backgrounds and mixed in public replay images. Only 34 local positive crops were in the training group. [Training](training.json) stopped after 22 epochs. Epoch 12 achieved the best validation Dice at a probability threshold of 0.10. This threshold is a segmentation decision, with no interpretation as an event probability.

On the [58 validation crops](val.json), the release scored 0.017 Dice. The fine-tuned checkpoint scored 0.358. A [separate validation comparison](selection.json) selected flip averaging plus shape filtering, raising validation Dice to 0.370 and event precision to 0.346. Testing followed that decision. Identical reference labels, 45-pixel minimum predicted event area and one-to-one event matching at IoU ≥ 0.25 apply to every row.

## Held-out performance

| Configuration | Pixel IoU | Dice | Event hits / predictions | Event precision | Event recall | Event F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original release | 0.005 | 0.010 | 2 / 167 | 0.012 | 0.154 | 0.022 |
| Original weights with per-crop scaling | 0.005 | 0.009 | 1 / 178 | 0.006 | 0.077 | 0.010 |
| Retrained checkpoint | 0.145 | 0.253 | 4 / 19 | 0.211 | 0.308 | 0.250 |
| Retrained with selected inference settings | 0.174 | **0.297** | 6 / 25 | **0.240** | 0.462 | 0.316 |

The selected settings improved event recall at a cost of four extra false events on negative chips compared with the raw checkpoint. Pixel precision was 0.259 and recall was 0.347. The 95% date-bootstrap intervals were **0.160–0.395 for Dice** and **0.111–0.389 for event precision**. Neither interval reaches its target. The intervals describe sampling variability conditional on the reviewed corpus. They omit uncertainty in the labels and candidate sampling.

| Reviewed negatives only | False events | Per 100 km² |
| --- | ---: | ---: |
| Original release | 142 | 11.05 |
| Contrast change only | 137 | 10.67 |
| Retrained checkpoint | 8 | 0.62 |
| Retrained with selected settings | 12 | 0.93 |

The denominator is 1,284.51 km² of valid exposure over 49 negative chips. Eleven of those chips produced at least one false event with the selected settings. Seven additional unmatched predictions occurred on positive chips. A failed match can be a partial true trace below the overlap criterion, a duplicate, a missing annotation or a spurious line.

| Test group | Chips | Reference components | Matched / predicted | Dice |
| --- | ---: | ---: | ---: | ---: |
| 2022 | 23 | 5 | 2 / 14 | 0.190 |
| 2023 | 15 | 5 | 2 / 6 | 0.364 |
| 2024 | 24 | 3 | 2 / 5 | 0.349 |
| Ascending | 42 | 8 | 2 / 11 | 0.251 |
| Descending | 20 | 5 | 4 / 14 | 0.340 |

The year and orbit rows are different groupings of the same test observations. With only 13 positive test crops across eight positive dates, these figures cannot establish a trend.

## Where it fails

![All held-out positives and the three largest false-positive areas on negative chips](holdout.jpg)

The model often finds the high-contrast section near a hull and truncates the rest. For example, `20220211T01_0` covers a short portion of the marked trail. Strong radar sidelobes extending from a bright vessel account for large false responses in `20221126T14_0` and `20230606T14_1`. Three positive chips received no selected prediction at all. The best next experiment would add sidelobe-specific negative labels and independently traced distal wake extents, then assess the change on newly reserved dates.

## Transfer and release decision

| Separate cohort | Release Dice | Raw retrained Dice | Release event precision | Raw retrained event precision |
| --- | ---: | ---: | ---: | ---: |
| [UEIKAP, 78 chips](public-transfer.json) | 0.442 | 0.157 | 0.325 | 0.235 |
| [Original local pilot, 3 chips](local-transfer.json) | 0 | 0.076 | 0 | 0 |

The local adaptation trades away substantial recall on the public data. Its pixel recall there was 0.089. The public imagery uses false-colour proxies and has different annotation conventions. Local improvement does not justify a general replacement. Keep the checkpoint offline, retain the original map and leave dark-vessel alerts disabled. The experiment assesses visible wake masks only. It provides no new evidence on deliberate AIS shutdown, vessel speed or size.

**Checkpoint record** · Epoch 12, SHA-256 `fdb17a59a0a36e1fda5571d097611b5de7bdde628e83bd915a21f269863f0957`. The local research bundle includes the weights, selection file and 62 georeferenced prediction masks. Large training data and checkpoint files remain outside Git. See [reproduction instructions](METHODS.md) for the public data sources and commands.

All 62 exported masks matched the source grids and reproduced the recorded pixel counts and event assignments. Replaying `20230606T14_0` on CPU changed one of 262,144 binary mask pixels relative to the GPU batch. Small numerical differences at the decision threshold can affect exact reproduction.
