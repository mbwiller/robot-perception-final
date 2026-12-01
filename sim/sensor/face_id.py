"""Face detection and identity embedding for the zoom camera: the face CNN that the project models as a sensor.

Pretrained InsightFace "buffalo_l" models run with onnxruntime (no training here):
    det_10g.onnx     SCRFD face detector with five landmarks
    w600k_r50.onnx   ArcFace ResNet-50 identity embedding (512-d)

A look's measurement is the cosine similarity between the embedding of the detected face and the reference
embedding of the missing person. The models are for non-commercial research use (InsightFace licence).

    fid = FaceID()
    faces = fid.detect(bgr_image)                 # list of {"box", "score", "kps"}
    emb = fid.embed(bgr_image, faces[0]["kps"])   # unit 512-vector
    s = float(emb @ reference)                    # similarity score in [-1, 1]
"""
import pathlib

import cv2
import numpy as np
import onnxruntime as ort

MODELS = pathlib.Path(__file__).resolve().parent / "models" / "buffalo_l"
# ArcFace alignment template for a 112 x 112 crop: eyes, nose tip, mouth corners (pixels)
TEMPLATE = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]])


def _similarity(src, dst):
    """Least-squares similarity transform (Umeyama) taking src points to dst points; returns a 2 x 3 matrix."""
    mu_s, mu_d = src.mean(0), dst.mean(0)
    s, d = src - mu_s, dst - mu_d
    U, S, Vt = np.linalg.svd(d.T @ s / len(src))
    D = np.diag([1.0, np.sign(np.linalg.det(U) * np.linalg.det(Vt))])
    R = U @ D @ Vt
    scale = np.trace(np.diag(S) @ D) / s.var(0).sum()
    return np.hstack([scale * R, (mu_d - scale * R @ mu_s)[:, None]])


class FaceID:
    def __init__(self, det_size=640, det_thresh=0.5, providers=("CPUExecutionProvider",)):
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        self.det = ort.InferenceSession(str(MODELS / "det_10g.onnx"), opts, providers=list(providers))
        self.rec = ort.InferenceSession(str(MODELS / "w600k_r50.onnx"), opts, providers=list(providers))
        self.det_size, self.det_thresh = det_size, det_thresh
        self.det_in, self.rec_in = self.det.get_inputs()[0].name, self.rec.get_inputs()[0].name

    # ------------------------------------------------------------------------------------------------------------
    def detect(self, bgr, max_faces=0):
        """Faces in a BGR uint8 image, strongest first. box = (x0, y0, x1, y1), kps = (5, 2), in image pixels."""
        h, w = bgr.shape[:2]
        size = self.det_size
        scale = min(size / w, size / h)
        nw, nh = int(round(w * scale)), int(round(h * scale))
        canvas = np.zeros((size, size, 3), np.uint8)
        canvas[:nh, :nw] = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
        blob = cv2.dnn.blobFromImage(canvas, 1.0 / 128.0, (size, size), (127.5, 127.5, 127.5), swapRB=True)
        outs = self.det.run(None, {self.det_in: blob})
        boxes, scores, kpss = [], [], []
        for i, stride in enumerate((8, 16, 32)):
            sc = outs[i].reshape(-1)
            bb = outs[i + 3].reshape(-1, 4) * stride
            kp = outs[i + 6].reshape(-1, 10) * stride
            n = size // stride
            gy, gx = np.mgrid[0:n, 0:n]
            centres = np.repeat(np.stack([gx, gy], -1).reshape(-1, 2) * stride, 2, axis=0).astype(np.float32)
            keep = sc >= self.det_thresh
            c, b, k = centres[keep], bb[keep], kp[keep]
            boxes.append(np.column_stack([c[:, 0] - b[:, 0], c[:, 1] - b[:, 1], c[:, 0] + b[:, 2], c[:, 1] + b[:, 3]]))
            kpss.append((k.reshape(-1, 5, 2) + c[:, None, :]))
            scores.append(sc[keep])
        boxes, scores, kpss = np.vstack(boxes) / scale, np.concatenate(scores), np.vstack(kpss) / scale
        if not len(scores):
            return []
        idx = cv2.dnn.NMSBoxes([[float(b[0]), float(b[1]), float(b[2] - b[0]), float(b[3] - b[1])] for b in boxes],
                               scores.tolist(), self.det_thresh, 0.4)
        idx = sorted(np.asarray(idx).reshape(-1).tolist(), key=lambda i: -scores[i])
        if max_faces:
            idx = idx[:max_faces]
        return [{"box": boxes[i], "score": float(scores[i]), "kps": kpss[i]} for i in idx]

    def align(self, bgr, kps):
        """112 x 112 aligned face crop from the five landmarks."""
        return cv2.warpAffine(bgr, _similarity(np.asarray(kps, float), TEMPLATE), (112, 112), borderValue=0.0)

    def embed_crop(self, crop_bgr):
        blob = cv2.dnn.blobFromImage(crop_bgr, 1.0 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True)
        e = self.rec.run(None, {self.rec_in: blob})[0][0]
        return e / np.linalg.norm(e)

    def embed(self, bgr, kps):
        return self.embed_crop(self.align(bgr, kps))

    def best_face(self, bgr):
        """(embedding, face dict) of the strongest detection, or (None, None)."""
        faces = self.detect(bgr, max_faces=1)
        if not faces:
            return None, None
        return self.embed(bgr, faces[0]["kps"]), faces[0]


def eye_distance_px(face):
    """Inter-ocular distance in pixels: the resolution variable n_e of the sensor model."""
    return float(np.linalg.norm(face["kps"][0] - face["kps"][1]))
