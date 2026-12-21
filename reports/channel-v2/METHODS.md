# Channel Islands retraining protocol

This experiment measures the transfer of the public WakeWatch U-Net to Sentinel-1 RTC patches in the Santa Barbara Channel. The app's release and its [original experiment](../REPORT.md) remain separate. The two primary goals are pooled Dice ≥ 0.60 and event precision ≥ 0.75, evaluated on the same local test dates.

## Scope and sampling

| UTC year | Acquisition records | Inspected windows | Positive | Hard negative | Excluded |
| --- | ---: | ---: | ---: | ---: | ---: |
| [2022](../../data/manifest-2022.json) | 59 | 130 | 16 | 96 | 18 |
| [2023](../../data/manifest-2023.json) | 59 | 117 | 20 | 76 | 21 |
| [2024](../../data/manifest-2024.json) | 51 | 115 | 24 | 77 | 14 |
| Total | 169 | 362 | 60 | 249 | 53 |

The source is [Microsoft Planetary Computer's RTC collection](https://planetarycomputer.microsoft.com/dataset/sentinel-1-rtc). Contains modified Copernicus Sentinel data (2022–2024). The pilot catalog filter requires IW, 10 m pixel spacing, VV and VH. A 40 m VV overview centered on the shipping corridor supplies candidate bright components. The sampler keeps geographically separated targets and some fixed controls. It subsamples a recurrent stationary return to reduce duplication. The native 10 m windows include the sanctuary and surrounding corridor. They are enriched for bright returns and assess performance conditional on this sampling method.

The assistant reviewed radar imagery without using U-Net predictions or AIS identities as reference labels. Read the [review procedure and limitations](../../data/annotations/README.md) before interpreting the masks. The 60 positive chips include 64 provisional polygons. The negative set includes ship-like returns without a recognizable wake, persistent infrastructure, wave texture and other sources of false alarms. These examples have no independent expert verification. A negative means no convincing wake was visible in that chip. It cannot establish that no vessel was present.

## Split and training

| Group | Dates | Positive chips | Negative chips | Connected wake components |
| --- | ---: | ---: | ---: | ---: |
| Training | 55 | 34 | 155 | 34 |
| Validation | 14 | 13 | 45 | 15 |
| Testing | 18 | 13 | 49 | 13 |

The date grouping keeps all overlapping UTC dates from the original local and UEIKAP experiments in their original partitions. The remaining dates are assigned by a seeded search balancing years, orbits and positive and negative counts around a 60/20/20 allocation. The [manifest](../../data/annotations/channel-v2.json) freezes the assignments. No retained windows overlap within the same acquisition. The segmentation model receives no coordinates, date, AIS, target position or annotations as input features. Recurring locations can still occur across different dates.

The release ResNet34 U-Net initializes the retraining run. Model inputs are VV, Lee-filtered VV and VH. A 3 × 3 filter operates in linear power. The GSHHG buffered land mask excludes coastal returns. The retrained model clips and scales each channel by the current chip's valid-water 1st and 99th percentiles, with no pooled test-set statistics. The comparison includes the original model with this input change alone.

Each training epoch uses 155 local negatives and 155 positive-side samples. The latter include 143 samples drawn with repetition from the 34 local positives plus 12 UEIKAP replay examples from a fixed 72-chip pool. Replay uses only the public training group, excluding validation and test dates. The experiment uses AdamW at 0.0001, batch size four, mixed precision, an equal mixture of Dice and focal losses, flips, quarter turns, translations and intensity perturbations. The [configuration](../../configs/channel-v2.json) caps training at 36 epochs with patience 10. The epoch and threshold maximize pooled validation Dice.

The primary comparison uses that raw checkpoint. A secondary inference experiment compares the same threshold under four settings, with or without flip averaging and with or without a shape filter. Averaging uses identity, horizontal, vertical and both flips after undoing spatial transformations. The filter removes components smaller than 180 pixels, shorter than 35 pixels along both image axes, or with a major-to-minor covariance eigenvalue ratio below four. It keeps the surviving mask outlines. Selection maximizes 0.6 × Dice + 0.4 × event F1 on validation, with simpler settings winning exact ties. The selection file pins the checkpoint and dataset digests.

## Metrics and interpretation

Dice and IoU pool valid pixels. Event metrics use the same [scoring code](../../src/evaluate.py) as the release. Predicted 8-connected components must have at least 45 pixels. One-to-one Hungarian matching accepts component IoU ≥ 0.25. Event precision divides matched components by predicted components. Event recall divides matches by labeled components. Precision should be read alongside recall because suppressing almost all events can make precision appear high. False alarms per 100 km² divide predicted events on reviewed negatives by their valid-water exposure. This rate does not estimate the rate in unsampled waters.

The 95% percentile intervals resample complete acquisition dates 2,000 times, retaining all images on each date. Replicates with an undefined denominator are omitted and counted. A small number of positive dates and provisional labels limit inference. The public and three-chip pilot transfer checks have different sampling and annotation conventions. They are reported separately.

## Reproduce

Run from the repository root in the research environment. GPU training and several GB of local storage are recommended. The default raw cache is `data/raw` and derived datasets default to `data/training`. The `WAKE_CACHE` and `WAKE_TRAIN` environment variables can relocate those data caches. The model output directory defaults to `data/training/channel-v2-model`.

```sh
python -m pip install -r requirements.txt torch==2.8.0 torchvision==0.23.0
python -m src.reproduce weights
python -m src.reproduce public
python -m src.dataset
python -m src.channel
python -m src.adapt
python -m src.channel_eval
python -m src.channel_review select
python -m src.channel_eval --split test --legacy
python -m src.channel_review review
python -m pytest -q
```

The legacy comparison additionally needs the three local pilot chips prepared with the [original instructions](../../README.md#rebuild-the-data-and-train). Omit `--legacy` when running only the expanded benchmark. To resume a matching run use `python -m src.adapt --resume`. The archived scores were produced on an RTX 4060 with PyTorch 2.5.1+cu121 and torchvision 0.20.1. Accelerator kernels and software versions can affect the selected checkpoint.

The frozen-manifest route downloads only the reviewed patches and checks georeferencing. To repeat candidate discovery separately run `python -m src.survey scout`, `python -m src.survey vv` and `python -m src.survey vh`. The new [notebook](../../notebooks/05_channel_islands_2022_2024.ipynb) defaults to reading published metrics.

The training code saves `history.json`, `best.pt` and `resume.pt` outside Git. The review command exports test prediction masks into the checkpoint's `masks` folder. Values are 0 for background, 1 for wake and 255 for no data. Every file uses the manifest's north-up EPSG:32611 transform. Use the chip-aware preprocessing in `src.adapt` for this checkpoint. The production Space still applies the original fixed normalization.
