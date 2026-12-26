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

Weight file `model.pt` contains model parameters, training normalization limits and the selected threshold. Archive requests use ZeroGPU when available. If the GPU call fails, the same job runs on the Space CPU with identical weights. The `device` field identifies which path returned the result. These detections are unverified. They cannot establish whether a vessel switched off its transmitter.

The dashboard uses `analyze_window` for selected VV windows with optional VH. It sends centidecibel samples, product, orbit and a WGS84, Web Mercator or UTM grid. AIS stays on the matching service. The Space reprojects to 10 m on CPU and returns a preview, uncalibrated heatmap, quality diagnostics and wake polygons. Only the Channel Islands pilot has shoreline masking.

The experimental fallback `mumbai-vv.pt` uses VV, Lee-filtered VV and local VV contrast. It runs for absent VH, coverage below 90% of usable VV, or at least half of paired VH values below the release floor. Its 2022–2024 Mumbai training data include provisional image traces and training-only Channel Islands examples. On 14 held-out Mumbai crops it scored 0.347 Dice and matched one of seven predicted components to the two reference traces. False positives are common. No dark-vessel conclusions should be drawn.

The bundled `shoreline.json` is an EPSG:32611 extract of GSHHG full-resolution land polygons clipped to the study area plus a margin, buffered 200 m, simplified by 7 m and rounded to metres. See [GSHHG licensing](GSHHG-LICENSE.txt).

Training data include Mazzeo et al., [UEIKAP](https://doi.org/10.5281/zenodo.18391027), CC BY 4.0. Contains modified Copernicus Sentinel data (2022–2024), processed by Microsoft Planetary Computer. Includes a NOAA national marine sanctuary boundary and derived GSHHG shoreline masks. See the [model card](https://github.com/SparshBhurke/WakeWatch/blob/main/reports/MODEL_CARD.md) for scope, limitations and validation.
