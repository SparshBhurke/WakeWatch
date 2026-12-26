# WakeWatch U-Net v1

This card covers the original dual-band release. See the [separate Mumbai VV model card](MUMBAI.md) for the experimental upload fallback, selection policy and held-out results.

This card covers the public demo checkpoint. The [Channel Islands v2 experiment](channel-v2/README.md) evaluates a separate fine-tune and expanded local reference set.

**Status** · Experimental binary segmentation of visible radar wake signatures. The release is suitable for an interactive research demonstration and error analysis. It falls short of the validation targets for surveillance.

[Weights](https://huggingface.co/spaces/SparshBhurke/wakewatch/blob/51c10cb65dabca0e667648dcb060651caa20a273/model.pt) · [Code](../src/model.py) · [Configuration](../configs/experiment.json) · [History](training.json) · [Validation report](REPORT.md)

## Checkpoint and inputs

- SHA-256 `6ba8cf936b1e30c045c8a981ea06a8aa8088d34926f71950d43380c08345fcd2`. The compact PyTorch checkpoint includes parameters, normalization limits and decision threshold. The reproduction script verifies the digest and uses a weights-only loader.
- A U-Net with an ImageNet-initialized ResNet34 encoder predicts one logit per pixel. The deployed threshold is 0.20, selected by maximum validation Dice at epoch 19. Overlapping 512 × 512 predictions are averaged using tapered weights before applying the threshold.
- The Space accepts a known historical tile ID. Its inputs are VV, Lee-filtered VV and VH in dB on a north-up 10 m UTM 11N grid. The 3 × 3 Lee filter operates on linear power. Scaling uses the training 1st and 99th percentiles, with invalid pixels excluded from prediction.
- The [UEIKAP release](https://doi.org/10.5281/zenodo.18391027) by Mazzeo et al. supplies the public labels and false-colour previews, licensed CC BY 4.0. Each PNG's blue and green channels were log-transformed, standardized and mapped to approximate contrast scales. The resulting proxy channels and the locally measured backscatter have different distributions. This domain shift is a major limitation.
- Contains modified Copernicus Sentinel data (2024) via [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/sentinel-1-rtc). Further data credits are in the [README](../README.md#data-and-credits).

## Training and evaluation

A local RTX 4060 ran 25 epochs with batch size 4, AdamW at 0.0001, mixed precision and an equal mixture of Dice and focal losses. Focal parameters were alpha 0.80 and gamma 2. Training used 351 public chips. Validation used April 1, 2024 (86 chips), and testing used March 13 (78 chips). Dates were regrouped independently of the published folder split. The pilot fine-tune is excluded from this release.

| Test set | Chips | IoU | Dice | Pixel precision | Pixel recall | Event precision |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| UEIKAP | 78 | 0.284 | 0.442 | 0.382 | 0.524 | 0.325 |
| Channel Islands, provisional | 3 | 0 | 0 | 0 | 0 | 0 |

The test dates are disjoint from training. The local test includes only one provisional positive. Neither cohort establishes performance across sea conditions. Event metrics use chip components at IoU ≥ 0.25, before the full-tile geometry filters. See [public](evaluation.json) and [local](channel.json) metrics.

## Output and appropriate use

The Space returns georeferenced wake outlines, mean component scores, estimated origins, geometry and nullable experimental attributes. The score has no calibrated probabilistic interpretation. AIS associations are calculated separately in FastAPI. Labels such as **matched** describe compatibility under heuristic gates. They do not identify the vessel with certainty.

No reviewed estimate of population recall, speed error or reliable local size classification is available. Wake visibility varies with sea state, speed, viewing geometry and sensor resolution. Winds, slicks and internal waves can mimic wakes. Do not infer an absent vessel from an empty mask, deliberate radio silence from a missing match, or illegal activity from a location. The release is unsuitable for enforcement, navigation or safety decisions.
