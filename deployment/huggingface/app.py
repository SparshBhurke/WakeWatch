import json
from functools import lru_cache
from pathlib import Path

import gradio as gr
import spaces
import torch

from src.inference import Engine
from src.upload_radar import predict_window

ROOT = Path(__file__).resolve().parent
engine = Engine(ROOT, ROOT / "model.pt", "cuda" if torch.cuda.is_available() else "cpu")


@spaces.GPU(duration=25)
def predict(tile_id):
    if tile_id not in engine.tiles:
        raise gr.Error("Unknown tile")
    return engine.predict(tile_id)


@lru_cache(maxsize=1)
def window_engine():
    # A bounded window fits the host CPU and does not consume the catalog's GPU quota.
    torch.set_num_threads(2)
    return Engine(ROOT, ROOT / "model.pt", "cpu")


def analyze_window(payload):
    if not isinstance(payload, str) or len(payload) > 5_600_000:
        return {"error": "Choose a smaller radar window."}
    try:
        return predict_window(window_engine(), json.loads(payload))
    except (ValueError, TypeError, OverflowError, KeyError):
        return {
            "error": "Check the projection, 5–20 m spacing and valid water pixels. Use a window under 15 km."
        }


with gr.Blocks() as app:
    gr.Markdown("# WakeWatch\nExperimental Sentinel-1 wake segmentation · Channel Islands, 2024")
    tile = gr.Dropdown(list(engine.tiles), value="20240811T14_0", label="Historical tile")
    submit = gr.Button("Segment wakes")
    result = gr.JSON(label="GeoJSON · unverified model output")
    submit.click(
        predict,
        inputs=tile,
        outputs=result,
        api_name="predict",
        concurrency_limit=1,
        concurrency_id="model",
    )
    # The dashboard supplies numeric samples only. Never accept remote paths or Gradio files.
    payload = gr.Textbox(visible=False)
    run_window = gr.Button(visible=False)
    run_window.click(
        analyze_window,
        inputs=payload,
        outputs=gr.JSON(visible=False),
        api_name="analyze_window",
        concurrency_limit=1,
        concurrency_id="model",
    )

if __name__ == "__main__":
    app.queue(max_size=8).launch()
