# Mumbai VV v1

WakeWatch uses this experimental model for missing or unreliable VH in uploaded windows. Its output supports visual review. The model missed both targets on a very small test set. It has no independent Mumbai AIS validation. The Channel Islands archive retains its original checkpoint.

## Decision and input quality

The browser represents nodata separately for each band, converts linear power to dB once and sends signed centidecibels. The service warps each band separately. Only missing VV, the pilot shoreline mask and projection coverage exclude grid cells. Missing VH never erases a valid VV sample.

The service uses the lower of the paired share of usable VV before and after reprojection. A share below 90%, no usable VH or at least half of paired VH below the release floor selects the VV model for the whole window. A constant all-zero VH channel counts as absent. On the dual path, any remaining VH holes receive the observed VH median. The response counts these substitutions. Auto and Planetary RTC retain release scaling. Copernicus Raw and Earth Engine GRD use per-window 1st and 99th percentiles. These are provisional routing and contrast rules. They do not calibrate one backscatter product into another.

The VV U-Net receives VV in dB, a 3 × 3 Lee-filtered VV band and the difference between 5 × 5 and 41 × 41 valid-pixel VV means in dB. Each uses per-window 1st and 99th percentiles. Invalid cells are neutralized and excluded from output. Scores use a fixed 0–1 color scale. The model threshold is 0.35. Connected components still have to pass the same shape, line and origin checks used by the archive. The service reports the first rejection reason for each component. A bright heatmap region is not a confirmed vessel or evidence of illegal activity.

## Data and training

The survey reviewed 83 public [Sentinel-1 RTC](https://planetarycomputer.microsoft.com/dataset/sentinel-1-rtc) VV windows from 2022–2024 centered near 18.81° N, 72.80° E in UTM 43N. The 2 December 2024 pass was excluded before sampling for a separate regression check. The [manifest](../data/annotations/mumbai.json) retains 74 dates. Coordinates describe assistant-interpreted centerlines, estimated widths and negative crop offsets. Some traces could be slicks or fronts. Unmarked pixels inside selected crops are treated as background. No user files were used for training.

| Split | Dates | Provisional traces | Negative crops |
| --- | ---: | ---: | ---: |
| Training | 50 | 7 | 49 |
| Validation | 12 | 2 | 12 |
| Test | 12 | 2 | 12 |

The ResNet34 U-Net started from the [release weights](MODEL_CARD.md). Training balanced 49 negatives per epoch against repeated local positives and 16 examples sampled from 34 Channel Islands training positives. The optimizer used AdamW with a learning rate of 0.00008 and batch size four. The objective averaged Dice and focal losses. The RTX 4060 run used PyTorch 2.5.1+cu121. Validation Dice selected epoch 14 and the threshold from 0.15 to 0.90 in steps of 0.05. Training stopped after 24 epochs. Floating weights were saved in half precision and evaluated in float32 on CPU.

## Evaluation

[Metrics and SHA-256](mumbai-vv.json) cover 512 × 512 crops before the dashboard geometry filters. The evaluation counts connected predictions of at least 45 pixels. It pairs them one-to-one with references at IoU ≥ 0.25. Splits use different dates at the same location. These scores do not establish geographic generalization.

| Split | Dice | IoU | Event hits / predictions | Event precision | Event recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Validation | 0.235 | 0.133 | 1 / 3 | 0.333 | 0.500 |
| Test | 0.347 | 0.210 | 1 / 7 | 0.143 | 0.500 |

Five predictions occurred on 12 test negatives. The targets were 0.60 Dice and 0.75 event precision. The next experiment needs independently checked wakes, moving and anchored targets, different orbits, hard negatives, matched radiometry and a fresh test set. User uploads cannot trigger dark-candidate alerts.

## Reproduction

Use the [training environment](../README.md#rebuild-the-data-and-train) from the project root. The first two commands fetch both published checkpoints. To retrain, continue with the remaining commands in a separate checkout. Training writes a local checkpoint and evaluation replaces the local report.

```sh
python -m src.reproduce weights
python -m src.reproduce vv
python -m src.channel
python -m src.mumbai_data --labels
python -m src.mumbai_train
python -m src.mumbai_train --evaluate
```

Use `--resume` on the training command after an interruption. Hardware differences can change the selected epoch. The original radar windows and model binaries stay outside ordinary Git history.

Contains modified Copernicus Sentinel data (2022–2024), processed by Microsoft Planetary Computer. The initialization used [UEIKAP](https://doi.org/10.5281/zenodo.18391027), Mazzeo et al., CC BY 4.0.
