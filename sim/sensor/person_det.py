"""Person detection for the wide camera: the detector network that the project models as a sensor
(MODEL_SPEC.md section 4.2).

Pretrained YOLOX-s (Megvii, Apache-2.0 licence, trained on COCO), run with onnxruntime. No training here. The model
file is fetched once from the YOLOX project's GitHub release into sensor/models/yolox/.

A wide frame is 2028 x 1520 px and a person in it is 15 to 50 px tall, far smaller than the 640 px image the network
takes. So the frame is cut into overlapping tiles, each tile is enlarged by `upscale`, and the detections of all tiles
are merged. Only the "person" class is kept.

    det = PersonDetector()
    people = det.detect(bgr_image)          # [{"box": (x0, y0, x1, y1), "score": s}, ...], strongest first
"""
import pathlib
import urllib.request

import cv2
import numpy as np
import onnxruntime as ort

MODEL = pathlib.Path(__file__).resolve().parent / "models" / "yolox" / "yolox_s.onnx"
URL = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx"
SIZE = 640
PERSON = 0
UPSCALE = 2.0            # each tile is enlarged by this before the network sees it
OVERLAP = 96             # tile overlap in frame pixels: more than the tallest person the wide camera sees
SCORE = 0.30             # objectness x class score to count as a detection
NMS_IOU = 0.45
CONTAINED = 0.6          # a box with this share of itself inside a stronger box (or the reverse) is the same person


def ensure_model():
    if not MODEL.exists():
        MODEL.parent.mkdir(parents=True, exist_ok=True)
        print("fetching %s (36 MB) -> %s" % (URL, MODEL))
        tmp = MODEL.with_suffix(".part")
        urllib.request.urlretrieve(URL, tmp)
        tmp.replace(MODEL)
    return MODEL


def _grid():
    g, s = [], []
    for stride in (8, 16, 32):
        n = SIZE // stride
        yy, xx = np.mgrid[0:n, 0:n]
        g.append(np.stack([xx, yy], -1).reshape(-1, 2))
        s.append(np.full((n * n, 1), stride))
    return np.concatenate(g).astype(np.float32), np.concatenate(s).astype(np.float32)


# Where the network runs, best first: an NVIDIA card, any Windows graphics card, Apple's CoreML, else the processor.
# A frame is 63 tiles: about 1 s on a graphics card, several seconds on the processor alone.
FAST = ("CUDAExecutionProvider", "DmlExecutionProvider", "CoreMLExecutionProvider")


class PersonDetector:
    def __init__(self, score=SCORE, upscale=UPSCALE, providers=None):
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        if providers is None:
            have = ort.get_available_providers()
            providers = [p for p in FAST if p in have] + ["CPUExecutionProvider"]
        self.net = ort.InferenceSession(str(ensure_model()), opts, providers=list(providers))
        self.providers = self.net.get_providers()
        self.inp = self.net.get_inputs()[0].name
        self.score, self.upscale = score, upscale
        self._g, self._s = _grid()

    def _run(self, tile_bgr):
        """Person boxes in one tile of at most SIZE x SIZE pixels (already enlarged): (n, 4) boxes, (n,) scores."""
        h, w = tile_bgr.shape[:2]
        canvas = np.full((SIZE, SIZE, 3), 114, np.uint8)
        canvas[:h, :w] = tile_bgr
        blob = np.ascontiguousarray(canvas.transpose(2, 0, 1)[None], dtype=np.float32)      # BGR, 0..255, as trained
        out = self.net.run(None, {self.inp: blob})[0][0]
        sc = out[:, 4] * out[:, 5 + PERSON]
        keep = sc >= self.score
        if not keep.any():
            return np.zeros((0, 4), np.float32), np.zeros(0, np.float32)
        o, g, s = out[keep], self._g[keep], self._s[keep]
        cxy = (o[:, :2] + g) * s
        wh = np.exp(o[:, 2:4]) * s
        return np.concatenate([cxy - wh / 2, cxy + wh / 2], axis=1), sc[keep]

    def detect(self, bgr):
        """People in a BGR uint8 frame, strongest first. Boxes are in frame pixels."""
        H, W = bgr.shape[:2]
        t = int(round(SIZE / self.upscale))                       # tile size in frame pixels
        step = t - OVERLAP

        def starts(n):
            if n <= t:
                return [0]
            xs = list(range(0, n - t, step))
            return xs + [n - t]

        boxes, scores = [], []
        for y0 in starts(H):
            for x0 in starts(W):
                tile = bgr[y0:y0 + t, x0:x0 + t]
                if self.upscale != 1.0:
                    tile = cv2.resize(tile, None, fx=self.upscale, fy=self.upscale, interpolation=cv2.INTER_CUBIC)
                b, s = self._run(tile[:SIZE, :SIZE])
                if len(s):
                    boxes.append(b / self.upscale + np.array([x0, y0, x0, y0], np.float32))
                    scores.append(s)
        if not boxes:
            return []
        boxes, scores = np.concatenate(boxes), np.concatenate(scores)
        idx = cv2.dnn.NMSBoxes([[float(b[0]), float(b[1]), float(b[2] - b[0]), float(b[3] - b[1])] for b in boxes],
                               scores.tolist(), self.score, NMS_IOU)
        idx = sorted(np.asarray(idx).reshape(-1).tolist(), key=lambda i: -scores[i])
        # The network often puts a second box on half of a person, inside the box on the whole person. The two overlap
        # by less than NMS_IOU, so the usual test keeps both and one person would count as two. In the searches with
        # Unreal in the loop of 2 Dec such pairs have a contained share of 0.9 and more; boxes on two people, 0.53 at most.
        keep = []
        for i in idx:
            if all(contained(boxes[i], boxes[j]) < CONTAINED for j in keep):
                keep.append(i)
        return [{"box": tuple(float(v) for v in boxes[i]), "score": float(scores[i])} for i in keep]


def contained(a, b):
    """The share of the smaller of two boxes that lies inside the other."""
    inter = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return inter / (min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])) + 1e-9)


def iou(a, b):
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-9)


def match(detections, truth_boxes, min_iou=0.3):
    """Pair detections with true person boxes, best overlap first. A detection also counts for a person when its
    centre lies in the person's box and it overlaps by at least a tenth (a tight box on a partly hidden person).
    Returns ({person key: detection index}, [indices of detections that match nobody])."""
    pairs = []
    for k, tb in truth_boxes.items():
        for j, d in enumerate(detections):
            v = iou(d["box"], tb)
            cx, cy = 0.5 * (d["box"][0] + d["box"][2]), 0.5 * (d["box"][1] + d["box"][3])
            if v >= min_iou or (v >= 0.1 and tb[0] <= cx <= tb[2] and tb[1] <= cy <= tb[3]):
                pairs.append((v, k, j))
    hit, used = {}, set()
    for v, k, j in sorted(pairs, reverse=True):
        if k not in hit and j not in used:
            hit[k] = j
            used.add(j)
    return hit, [j for j in range(len(detections)) if j not in used]
