---
title: WakeWatch
emoji: 🌊
colorFrom: blue
colorTo: indigo
sdk: gradio
sdk_version: 6.12.0
python_version: "3.11"
app_file: app.py
---

# WakeWatch · Sentinel-1 inference

Experimental U-Net with a ResNet34 encoder. Choose an archived VV/VH tile and submit it to obtain georeferenced wake hypotheses. The [WakeWatch repository](https://github.com/SparshBhurke/WakeWatch) contains the training code, evaluation, AIS matcher and map frontend. The `predict` endpoint accepts one catalog ID. No live tracking.

Weight file `model.pt` contains model parameters, training normalization limits and the selected threshold. These detections are unverified. They cannot establish whether a vessel switched off its transmitter.

Training data include Mazzeo et al., [UEIKAP](https://doi.org/10.5281/zenodo.18391027), CC BY 4.0. Contains modified Copernicus Sentinel data (2024), processed by Microsoft Planetary Computer. Includes a NOAA national marine sanctuary boundary and derived GSHHG shoreline masks. See the [model card](https://github.com/SparshBhurke/WakeWatch/blob/main/reports/MODEL_CARD.md) for scope, limitations and validation.
