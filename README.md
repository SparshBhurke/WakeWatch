# WakeWatch

Sentinel-1 wake segmentation and historical AIS association around the Channel Islands National Marine Sanctuary. This research demo runs a U-Net on archived radar tiles, fits wake geometry and matches interpolated vessel tracks. A missing association cannot establish intentional AIS shutdown, fishing, or a violation.

[Inference Space](https://huggingface.co/spaces/SparshBhurke/wakewatch) · [Model card](reports/MODEL_CARD.md) · [Experiments and limitations](reports/REPORT.md)

## Run the map locally

From the repository root with Python 3.11 and a virtual environment, run

```sh
python -m pip install -r deployment/render/requirements.txt
python -m uvicorn deployment.render.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Open [localhost:8000](http://127.0.0.1:8000). The initial August 11 example is a saved prediction. **Run inference** submits the selected tile ID to the public Space. Saved predictions, image previews, the contextual chart, map controls and SQLite AIS windows work offline. A saved result is always identified as such.

## Architecture

The browser calls the same-origin FastAPI service. It submits a catalog ID to the Gradio queue, reads its event stream, checks the returned geometry and associates it with read-only AIS observations. A bounded in-memory queue supports one worker and resets on restart. Set `SPACE_URL` to your own Gradio Space if needed. Optionally set a least-privilege `HF_TOKEN` on the server for authenticated requests. No client-side credentials are required.

Map colors distinguish matched, ambiguous and insufficient-evidence detections. Review flags stay disabled on this pilot catalog because a representative local calibration set is missing. Scores are uncalibrated. An empty result means no qualifying wake was found. It says nothing about the absence of vessels.

## Data and credits

- Contains modified Copernicus Sentinel data (2024). [Microsoft Planetary Computer Sentinel-1 RTC](https://planetarycomputer.microsoft.com/dataset/sentinel-1-rtc) supplied terrain-corrected gamma naught. The optional Earth Engine export is a separate sigma naught pathway.
- Mazzeo et al., [UEIKAP dataset](https://doi.org/10.5281/zenodo.18391027), CC BY 4.0. Training uses transformed false-colour SAR previews and rasterized wake polygons. Source imagery and weights are excluded from Git.
- [NOAA MarineCadastre](https://coast.noaa.gov/accessais/) historical AIS points, [NOAA sanctuary boundaries](https://sanctuaries.noaa.gov/library/imast_gis.html), [NOAA ETOPO 2022](https://www.ncei.noaa.gov/products/etopo-global-relief-model) bathymetry, and [GSHHG 2.3.7](https://github.com/GenericMappingTools/gshhg-gmt) coastlines. The chart and derived masks are for research context only.
- Leaflet 1.9.4, Manrope and IBM Plex Mono are bundled with their license notices.
