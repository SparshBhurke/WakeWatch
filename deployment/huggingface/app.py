from pathlib import Path

import gradio as gr
import spaces
import torch

from src.inference import Engine

ROOT = Path(__file__).resolve().parent
engine = Engine(ROOT, ROOT / "model.pt", "cuda" if torch.cuda.is_available() else "cpu")


@spaces.GPU(duration=25)
def predict(tile_id):
    if tile_id not in engine.tiles:
        raise gr.Error("Unknown tile")
    return engine.predict(tile_id)


with gr.Blocks() as app:
    gr.Markdown("# WakeWatch\nExperimental Sentinel-1 wake segmentation · Channel Islands, 2024")
    tile = gr.Dropdown(list(engine.tiles), value="20240811T14_0", label="Historical tile")
    submit = gr.Button("Segment wakes")
    result = gr.JSON(label="GeoJSON · unverified model output")
    submit.click(predict, inputs=tile, outputs=result, api_name="predict", concurrency_limit=1)

if __name__ == "__main__":
    app.queue(max_size=8).launch()
