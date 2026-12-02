"""The camera between Unreal's render and the networks: exposure, encoding, sensor noise, blur and resolution.

Unreal delivers a frame as linear radiance (the "lin" capture channel, an EXR). A real camera meters the scene, sets
its exposure, and delivers 8 bits with noise; during the exposure the image also smears if the line of sight moves
(MODEL_SPEC.md section 5.2). Those steps are done here, the same way on every machine, so that light, wind and
visibility reach the networks through one stated model:

    lin = load_lin("frame.exr")                         # (H, W, 3) float, linear RGB
    img = develop(lin, meter="centre", light="dusk", blur_px=7.3, blur_deg=40.0, rng=rng)   # (H, W, 3) uint8, BGR

Also `degrade` (a coarser sensor: fewer pixels across the same view) for the resolution levels of campaign A.
"""
import math

import cv2
import numpy as np

GREY = 0.18                        # the camera exposes the metered region to this mean linear value
# Sensor noise as a standard deviation of the encoded 0..1 value (assumed, tag A): ISO 100 at midday, ISO 3200 at dusk.
NOISE = {"midday": 1.0 / 255.0, "dusk": 6.0 / 255.0}
# Exposure time [s] (MODEL_SPEC.md section 5.2, tag A)
EXPOSURE = {"midday": 1.0e-3, "dusk": 8.0e-3}


def load_lin(path):
    """Linear RGB of a "lin" capture, (H, W, 3) float32."""
    import OpenEXR
    with OpenEXR.File(str(path)) as f:
        ch = f.channels()
        a = np.asarray(ch["RGBA"].pixels if "RGBA" in ch else ch["RGB"].pixels)
    return np.ascontiguousarray(a[..., :3], dtype=np.float32)


def load_mask(path):
    """Custom-stencil value of every pixel of a "mask" capture, (H, W) int. Raises if the frame is not a stencil
    image: the first mask capture after the editor starts can come back as the plain picture, because the mask
    material's shader is still compiling."""
    import OpenEXR
    with OpenEXR.File(str(path)) as f:
        ch = f.channels()
        r = np.asarray(ch["RGBA"].pixels if "RGBA" in ch else ch["RGB"].pixels)[..., 0].astype(np.float64)
    if np.mean(np.abs(r - np.rint(r)) < 1e-3) < 0.999:
        raise ValueError("%s is not a stencil image (mask material not ready)" % path)
    return np.rint(r).astype(np.int32)


def luminance(lin):
    return 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]


def expose(lin, meter="frame"):
    """Scale linear radiance so the metered region has mean GREY. meter: "frame" (the whole frame, the wide camera)
    or "centre" (the middle half of the frame each way, the zoom camera aimed at a head)."""
    lum = luminance(lin)
    if meter == "centre":
        h, w = lum.shape
        lum = lum[h // 4: h - h // 4, w // 4: w - w // 4]
    return lin * (GREY / max(float(lum.mean()), 1e-9))


def encode(lin_exposed):
    """sRGB transfer curve, clipped to 0..1."""
    x = np.clip(lin_exposed, 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1.0 / 2.4) - 0.055)


def motion_blur(img, length_px, angle_deg):
    """Smear along a straight line of `length_px` pixels at `angle_deg`: the image moving across the sensor at
    constant rate during the exposure."""
    if length_px < 0.5:
        return img
    n = int(math.ceil(length_px)) | 1
    k = np.zeros((n, n), np.float32)
    c = (n - 1) / 2.0
    dx, dy = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
    m = max(8 * n, 16)
    for s in np.linspace(-0.5 * length_px, 0.5 * length_px, m):
        x, y = c + s * dx, c + s * dy
        x0, y0 = int(math.floor(x)), int(math.floor(y))
        for xi, wx in ((x0, 1 - (x - x0)), (x0 + 1, x - x0)):
            for yi, wy in ((y0, 1 - (y - y0)), (y0 + 1, y - y0)):
                if 0 <= xi < n and 0 <= yi < n:
                    k[yi, xi] += wx * wy
    k /= k.sum()
    return cv2.filter2D(img, -1, k, borderType=cv2.BORDER_REPLICATE)


def degrade(img, factor):
    """What a sensor with `factor` times fewer pixels across the same view delivers, shown at the original size:
    area-average down, then interpolate back up."""
    if factor <= 1.0:
        return img
    h, w = img.shape[:2]
    small = cv2.resize(img, (max(4, int(round(w / factor))), max(4, int(round(h / factor)))), interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


def develop(lin, meter="frame", light="midday", blur_px=0.0, blur_deg=0.0, factor=1.0, noise=None, rng=None):
    """Linear radiance -> the 8-bit BGR image the networks see.

    Order, as in a camera: exposure; the image smears on the sensor (`blur_px`, in pixels of the frame as rendered);
    the sensor samples it (`factor` > 1: a sensor with that many times fewer pixels across the view); encoding;
    noise on each sensor pixel. A coarser frame is then interpolated back to the rendered size, which is what a
    crop round a small distant head looks like when it is enlarged for the face network."""
    x = motion_blur(expose(lin, meter), blur_px, blur_deg)
    h, w = x.shape[:2]
    if factor > 1.0:
        x = cv2.resize(x, (max(4, int(round(w / factor))), max(4, int(round(h / factor)))), interpolation=cv2.INTER_AREA)
    x = encode(x)
    sigma = NOISE[light] if noise is None else noise
    if sigma > 0.0 and rng is not None:
        x = x + rng.normal(0.0, sigma, x.shape).astype(np.float32)
    x = np.clip(x, 0.0, 1.0).astype(np.float32)
    if factor > 1.0:
        x = np.clip(cv2.resize(x, (w, h), interpolation=cv2.INTER_CUBIC), 0.0, 1.0)
    return (x[..., ::-1] * 255.0 + 0.5).astype(np.uint8)
