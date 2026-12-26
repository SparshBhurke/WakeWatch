# WakeWatch

Sentinel-1 wake segmentation and historical AIS association around the Channel Islands National Marine Sanctuary. This research demo runs a U-Net on archived radar tiles, fits wake geometry and matches interpolated vessel tracks. A missing association cannot establish intentional AIS shutdown, fishing, or a violation.

[Project website](https://wakewatch-sar.onrender.com/) · [Open the live map](https://wakewatch-sar.onrender.com/dashboard) · [Two-minute video](reports/WakeWatch.mp4) · [Inference Space](https://huggingface.co/spaces/SparshBhurke/wakewatch) · [Model card](reports/MODEL_CARD.md) · [Technical report](reports/REPORT.md)

![WakeWatch showing an August 2024 radar tile, wake outline and AIS evidence](reports/dashboard.png)

## Channel Islands retraining study

The [2022–2024 study](reports/channel-v2/README.md) compares the release and a locally fine-tuned ResNet34 U-Net on identical held-out dates. The [expanded manifest](data/annotations/channel-v2.json) covers 309 reviewed crops from 144 acquisitions. It includes 60 provisional wake-positive crops and 249 challenging negatives. The live map continues to run the original checkpoint. See the [validation protocol](reports/channel-v2/METHODS.md), [CVAT polygons](data/annotations/channel-v2.xml) and [training notebook](notebooks/05_channel_islands_2022_2024.ipynb).

## Try the public demo

1. Start on **August 11, 2024** (`20240811T14_0`). The saved example loads without GPU time. Select **Run inference** to request a fresh prediction. The two hosts can take time to wake up.
2. Choose **Compare**. Drag the divider to compare the radar preview with the wake outline. Switch to **Analysis** and select the wake, then **Inspect origin**. Tap the yellow arrow to see the AIS report 201 m away. Export the [GeoJSON](reports/example.geojson).
3. Select the date, filter by **With wakes**, and compare the [December 21 tile](https://wakewatch-sar.onrender.com/dashboard?tile=20241221T01_0) inside the sanctuary with the [two ambiguous detections on September 4](https://wakewatch-sar.onrender.com/dashboard?tile=20240904T14_0). Yellow counts group nearby vessels at the current zoom. Tap a count to zoom in.
4. On a phone, use **Scene**, **Layers** or **Detections** along the bottom. Tapping a wake opens a compact evidence panel. Swipe the handle up to expand it or down to return to the map. The URL updates when you change tiles and opens that tile's saved result when shared.

**Research status** · The current model missed its accuracy goals. Public test Dice was 0.442. Only three local chips were held out, with zero overlap on their single provisional positive. Six full-tile hypotheses yielded two plausible AIS associations. All six lacked usable wave speeds. Size predictions and dark-vessel flags remain disabled in this catalog. Use this demo to review evidence and failure modes.

## Analyze your own files

1. Open [Upload data on the dashboard](https://wakewatch-sar.onrender.com/dashboard) and choose **My GeoTIFF**. Supply calibrated, north-up Sentinel-1 VV in WGS84 UTM, EPSG:4326 or EPSG:3857. VH is optional. Choose a second band or an aligned single-band VH file. For Copernicus Browser use Analytical, Raw VV and VH, Float32, 10 m, then **Copernicus Raw** and **Linear power**. Avoid rendered images, RGB composites and unprocessed SAFE measurements.
2. Enter the acquisition time in UTC, ideally at the center of the selected area. Choose **Decibels (dB)** or **Linear power** and the orbit if known. Target 10 m pixels. The Space accepts approximately 5–20 m sampling, resamples to 10 m and limits each projected dimension to 1,536 pixels. The browser reads one 128–1,024 pixel window per side. For a larger scene adjust the zero-based column and row offsets to select your area. Re-run on another window to move across the scene.
3. Add an optional comma-separated UTF-8 CSV. Use `MMSI,BaseDateTime,LAT,LON` plus optional `SOG,COG,Length` in knots, degrees and metres. Keep MMSI as nine digits, including leading zeros. Use ISO times with an explicit offset or UTC. Include reports on both sides of the acquisition with a gap of at most five minutes. The browser retains at most 20,000 valid reports within ±5 minutes. Use a regional extract for busy areas.
4. Choose **Analyze upload**. Review the wake outlines, AIS positions and evidence, then select **Export GeoJSON**. No AIS file means radar-only results with no archive matches. The app uses no historical traffic baseline for user files and keeps dark-candidate flags off. Outside the Channel Islands pilot area the shoreline mask is unavailable. Select open water there. The speed and size fields remain unavailable without supporting measurements.

To try CSV matching alone, open the [August 11 scene](https://wakewatch-sar.onrender.com/dashboard?tile=20240811T14_0), download the [example AIS CSV](deployment/render/static/ais-example.csv) and choose **Upload data → Archive tile + my AIS**. This reuses the saved wake polygons and recalculates associations exclusively from your reports. The sample contains ten NOAA MarineCadastre fixes for one vessel and produces an offset near 201 m.

**Data flow.** A browser worker uses GeoTIFF.js 3.0.5 and Papa Parse 5.7.2, bundled with their MIT licenses in `deployment/render/static/vendor`. Original files stay in the browser. Render receives radar samples at 0.01 dB precision with separate missing values per band, grid, product, orbit, UTC time and filtered AIS fields. Only radar, grid, product and orbit go to the Space. Uploads use CPU. Catalog inference uses ZeroGPU with CPU fallback. Render processes uploads in memory, marks job results as non-cacheable and clears them after five minutes or earlier on restart or eviction. Keep the tab open. Use only data you can share with these services.

### Mumbai VV fallback

**Input quality & scores** reports source band coverage, excluded grid fraction, scaling and rejected shapes. **Show wake heatmap** displays uncalibrated network scores before geometry checks. Exported GeoJSON contains diagnostics and accepted features only. A high pixel score alone cannot identify a vessel.

The experimental [Mumbai VV model](reports/MUMBAI.md) runs when VH is missing, sparse or below the training range. Its provisional held-out Dice was 0.347 and event precision was 0.143. The archive and healthy standard dual-band uploads retain the original model. The product selector controls scaling and the suggested input units. Check the units against your export.

## Run the map locally

From the repository root with Python 3.11 and a virtual environment, run

```sh
python -m pip install -r deployment/render/requirements.txt
python -m uvicorn deployment.render.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Open the [project website](http://127.0.0.1:8000/) or go straight to the [dashboard](http://127.0.0.1:8000/dashboard). The initial August 11 example is a saved prediction. **Run inference** submits the selected tile ID to the public Space. Saved predictions, image previews, the contextual chart, map controls and SQLite AIS windows work offline. A saved result is always identified as such.

The project page uses the saved August 11 GeoJSON and three v2 examples from the held-out set. Regenerate the latter with `python -m src.site_assets` after reproducing the [local evaluation](reports/channel-v2/METHODS.md). The opening ship illustration is AI-generated. All radar examples come from Sentinel-1.

Optional browser tests run against the in-process API using saved scenes. Install `pytest` and `playwright` in your development environment, run `python -m playwright install chromium` if Chrome is unavailable, then run `python -m pytest tests/test_dashboard.py -q`. These tests make no GPU requests.

## Architecture

The browser calls the same-origin FastAPI service. It submits a catalog ID to the Gradio queue, reads its event stream, checks the returned geometry and associates it with read-only AIS observations. A bounded in-memory queue supports one worker and resets on restart. Set `SPACE_URL` to your own Gradio Space if needed. Optionally set a least-privilege `HF_TOKEN` on the server for authenticated requests. No client-side credentials are required.

Map colors distinguish matched, ambiguous and insufficient-evidence detections. Review flags stay disabled on this pilot catalog because a representative local calibration set is missing. Scores are uncalibrated. An empty result means no qualifying wake was found. It says nothing about the absence of vessels.

## Reproduce a prediction on CPU

Use a separate Python 3.11 environment for research. Install a compatible PyTorch and torchvision pair for your hardware. The commands below use the same versions as the Space. The replay downloads a single historical tile and the checksum-verified model from a pinned Space revision. No Hugging Face login or Earth Engine project is needed.

```sh
python -m pip install -r requirements.txt torch==2.8.0 torchvision==0.23.0
python -m pytest -q
python -m src.reproduce predict --tile 20240811T14_0 > prediction.geojson
```

Expect one feature, a wake length near 3,977 m and a compatible AIS track. Small numerical differences can occur between CPU and GPU kernels. The included SQLite file supports offline replay of the associations alone with `python -m src.audit`. Use `python -m src.measurement` to compare the saved polygons with the pilot traces.

## Rebuild the data and train

The four [notebooks](notebooks) open with read-only examples. Install JupyterLab separately to run them interactively. The commands below write derived data and some tracked reports. Run them in a clean checkout. Keep several GB free for archives, raster products and checkpoints. The raw and training caches default to `data/raw` and `data/training`. Set `WAKE_CACHE` or `WAKE_TRAIN` to relocate input caches. The commands assume default paths.

**Local training patches** · Download the 20 original VV/VH windows using the published catalog. This route also fetches GSHHG for land exclusion. See the [CVAT instructions](data/annotations/README.md) to add labels.

```sh
python -m src.reproduce windows
python -m src.prepare
python -m src.dataset --cvat data/annotations/pilot.xml
```

**Public training and evaluation** · Verify the UEIKAP archive, rasterize the public labels and train with the dated split. Use `python -m src.train --resume` after an interruption. A GPU is recommended. The optional pilot experiment loads the local chips created above. For the published metrics use the release checkpoint, independent of a new run.

```sh
python -m src.reproduce public
python -m src.dataset
python -m src.train
python -m src.train --local --init data/training/run/best.pt --config configs/pilot.json --out data/training/pilot
python -m src.reproduce weights
python -m src.evaluate data/training/release.pt --output reports/evaluation.json
python -m src.evaluate data/training/release.pt --local --output reports/channel.json
python -m src.size_experiment
```

**Optional source refresh** · The map ships with the [2024 catalog](data/manifest-2024.json), [tile metadata](data/demo/tiles.json), NOAA boundary and five days of short AIS windows. To regenerate them, the following commands contact external archives and overwrite the corresponding files. The daily AIS ZIPs contain national coverage. For a smaller local export, pass a CSV path to `src.acquire.ais(day, scenes, source)`. The NOAA historical archive can have missing days.

```sh
python -m src.acquire --days 2024-07-18 2024-08-11 2024-09-04 2024-11-27 2024-12-21
python -m src.chart
python -m src.prepare --demo
python -m src.metadata
python -m src.reproduce vv
python -m src.package data/training/release.pt --snapshots
python -m src.audit
```

For the optional [Earth Engine](https://developers.google.com/earth-engine/guides/sentinel1) path, authenticate with `earthengine authenticate` and run `python -m src.acquire --gee-project YOUR_PROJECT`. Copy the individual Drive exports and matching JSON sidecars into a separate directory. Pass that directory to `python -m src.prepare --folder DIRECTORY`. Keep sigma naught experiments separate from the gamma naught catalog.

## Deployment and protocol

- Render uses a free Python web service from the repository root. Build with `pip install -r deployment/render/requirements.txt` and start with `uvicorn deployment.render.app.main:app --host 0.0.0.0 --port $PORT --workers 1`. Use `/health` as the health check. Only the public preview assets, read-only AIS windows, static frontend and lightweight Python API are needed at runtime.
- After preparing the demo, `python -m src.package data/training/release.pt` stages the Gradio Space in `data/raw/space`. Upload that folder to a Gradio Space with ZeroGPU hardware and point Render's `SPACE_URL` to its HTTPS app origin. The maintainer's `--publish` option targets the existing WakeWatch Space. Keep tokens in host secrets.
- The browser gets `/api/tiles`, posts `{"tile_id":"20240811T14_0"}` to `/api/infer`, and polls `/api/jobs/{job_id}` every two seconds. Render sends `{"data":["20240811T14_0"]}` to `/gradio_api/call/predict` and streams `GET /gradio_api/call/predict/{event_id}`. It validates the GeoJSON, attaches AIS evidence and returns the completed result. The saved route is `/api/tiles/{tile_id}/saved`.
- Browser calls use the same origin. Set `LOCAL_DEV=1` for development access from localhost or 127.0.0.1 on port 5173. The API accepts known catalog IDs or bounded numeric radar windows, with one concurrent job and five submissions per minute. The 20-entry registry expires catalog jobs after 15 minutes. Upload results expire after five minutes. A restart clears it. The 180-second deadline or a quota error allows a deliberate retry or a labeled saved result.

## Data and credits

- Contains modified Copernicus Sentinel data (2022–2024). [Microsoft Planetary Computer Sentinel-1 RTC](https://planetarycomputer.microsoft.com/dataset/sentinel-1-rtc) supplied terrain-corrected gamma naught. The optional Earth Engine export is a separate sigma naught pathway.
- Mazzeo et al., [UEIKAP dataset](https://doi.org/10.5281/zenodo.18391027), CC BY 4.0. Training uses transformed false-colour SAR previews and rasterized wake polygons. Source imagery and weights are excluded from Git.
- [NOAA MarineCadastre](https://coast.noaa.gov/accessais/) historical AIS points, [NOAA sanctuary boundaries](https://sanctuaries.noaa.gov/library/imast_gis.html), [NOAA ETOPO 2022](https://www.ncei.noaa.gov/products/etopo-global-relief-model) bathymetry, and [GSHHG 2.3.7](https://github.com/GenericMappingTools/gshhg-gmt) coastlines. The chart and derived masks are for research context only.
- Leaflet 1.9.4, Manrope and IBM Plex Mono are bundled with their license notices.
