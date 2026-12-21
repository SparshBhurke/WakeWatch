"""Render an offline Mercator relief chart from ETOPO elevations and GSHHG land."""

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject, transform_bounds
from scipy.ndimage import gaussian_filter
from shapely.ops import transform
from skimage.measure import find_contours

from .acquire import BUNDLE, CACHE, download, dump
from .prepare import coast


def build():
    bbox = [-120.32, 33.75, -119.02, 34.49]
    w, h = 3600, 2450
    tf = from_bounds(*transform_bounds(4326, 3857, *bbox), w, h)
    z = np.full((h, w), -900, dtype="float32")
    for lon, path in [(120, CACHE / "etopo.tif"), (135, CACHE / "etopo_west.tif")]:
        download(
            f"https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/15s/15s_surface_elev_gtif/ETOPO_2022_v1_15s_N45W{lon}_surface.tif",
            path,
        )
        with rasterio.open(path) as f:
            reproject(
                rasterio.band(f, 1),
                z,
                dst_crs=3857,
                dst_transform=tf,
                resampling=Resampling.cubic,
                init_dest_nodata=False,
            )
    land = rasterize(
        [(transform(Transformer.from_crs(32611, 3857, always_xy=True).transform, coast(0)), 1)],
        out_shape=z.shape,
        transform=tf,
    ).astype(bool)
    grad = np.gradient(gaussian_filter(z, 2))
    illumination = np.clip((grad[0] * 0.7 + grad[1]) * 0.92, -9, 9)
    zcolors = np.array([[6, 19, 33], [8, 30, 47], [12, 41, 57], [16, 50, 64], [20, 62, 74]])
    rgb = np.stack(
        [np.interp(z, [-1300, -600, -250, -100, 0], col) + illumination for col in zcolors.T],
        axis=-1,
    )
    rgb[land] = np.array([39, 64, 72]) + illumination[land, None] * 1.8
    im = Image.fromarray(np.clip(rgb, 0, 255).astype("uint8"))
    draw = ImageDraw.Draw(im, "RGBA")
    for level in range(-1200, 901, 25):
        for path in find_contours(z[::2, ::2], level):
            if len(path) > 10:
                draw.line(
                    [(2 * x, 2 * y) for y, x in path],
                    fill=(134, 196, 201, 39 if level % 100 == 0 else 19),
                    width=2 if level % 100 == 0 else 1,
                )
    for path in find_contours(land, 0.5):
        draw.line([(x, y) for y, x in path], fill=(116, 168, 169, 145), width=2)
    im.save(BUNDLE / "preview/chart.webp", quality=94)
    dump(BUNDLE / "preview/chart.json", bbox)


if __name__ == "__main__":
    build()
