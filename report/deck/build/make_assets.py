"""Images and chart data for the deck, all taken from the project's own renders and result files.

    ../../sim/.venv/bin/python make_assets.py      (from report/deck/build/)

Writes report/deck/assets/gen/: developed renders (jpg/png) and data.json, which common.py reads. Nothing here is
typed by hand: images are the renders the networks processed, numbers come from sim/data/ and report/figures/.
Needs the renders of this machine (sim/ue/renders/, not in git): campaign A's pose renders of one person, the
reference views of the island and the frames of one closed-loop run.
"""
import json
import pathlib
import sys

import cv2
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent                       # the project
SIM, REP = ROOT / "sim", ROOT / "report"
OUT = HERE.parent / "assets" / "gen"
sys.path[:0] = [str(SIM / d) for d in ("sensor", "campaigns", "model", "exchange", "world")] + [str(REP / "src")]

import camera as cam  # noqa: E402
import make_figures as MF  # noqa: E402  (the report's own helpers: the score table, cells, the fitted law)
import sensors as S  # noqa: E402
from params import Conditions, Params  # noqa: E402

P = Params()
RUN = "n16_s0001_present_midday_w0_v10000_info_walk"   # the search whose frames are on this machine
PERSON = "Asha"                                        # the missing person of that search
REN = SIM / "ue" / "renders"
data = {}


def save(name, img, q=90):
    p = OUT / name
    if name.endswith(".jpg"):
        cv2.imwrite(str(p), img, [cv2.IMWRITE_JPEG_QUALITY, q])
    else:
        cv2.imwrite(str(p), img)
    return p


def island():
    im = cv2.imread(str(REN / "refviews" / "aerial_south.png"))
    h, w = im.shape[:2]
    save("island.jpg", im[int(0.02 * h):int(0.98 * h)], 88)


def yaw_strip():
    """One person from four directions (campaign A, camera 20 deg above the face) and what the network scored."""
    rows = MF.face_table(SIM / "data")
    pose = MF.cell(rows, block="pose", n_e0=lambda x: float(x) >= 24.0)
    yaws = sorted({float(r["yaw_deg"]) for r in pose})
    out = {"elev": 20, "yaws": yaws, "measured": [], "se": [], "face_found": []}
    for y in yaws:
        m, se, ff = MF.stat(MF.cell(pose, yaw_deg=y, elev_deg=20.0))
        out["measured"].append(None if np.isnan(m) else round(m, 2))
        out["se"].append(None if np.isnan(se) else round(se, 3))
        out["face_found"].append(round(ff, 3))
    xs = np.linspace(0.0, 155.0, 156)
    out["law_x"] = [float(v) for v in xs]
    out["law_y"] = [round(float(v), 3) for v in MF.law(48.0, yaw=xs, elev=20.0)]
    out["people"] = len({r["person"] for r in pose})
    out["shown"] = []
    for y in (0, 60, 105, 150):
        lin = cam.load_lin(REN / "campaign_a" / ("%s_pose_y%03d_e20.exr" % (PERSON, y)))
        img = cam.develop(lin, meter="centre")
        img = img[60:60 + 760, 132:132 + 760]
        save("yaw_%03d.jpg" % y, cv2.resize(img, (560, 560), interpolation=cv2.INTER_AREA), 90)
        one = MF.cell(pose, person=PERSON, yaw_deg=float(y), elev_deg=20.0)
        z = [r["z"] for r in one if np.isfinite(r["z"])]
        out["shown"].append({"yaw": y, "z_this_person": round(float(np.mean(z)), 1) if z else None,
                             "d_all": out["measured"][yaws.index(float(y))], "found": out["face_found"][yaws.index(float(y))]})
    data["pose"] = out


def search_frames():
    """A wide frame with the detector's boxes, one person from it enlarged, and three zoom looks of the search."""
    log = json.loads((SIM / "data" / "closed_loop" / (RUN + ".json")).read_text())
    folder = REN / "closed_loop" / RUN
    frames = [json.loads(l) for l in open(folder / "frames.jsonl") if l.strip()]
    best = max(frames, key=lambda f: (sum(1 for b in f["boxes"] if b["person"] is not None), -f["t"]))
    im = cv2.imread(str(folder / "wide" / best["file"]))
    marked = im.copy()
    for b in best["boxes"]:
        x0, y0, x1, y1 = [int(round(v)) for v in b["box"]]
        cv2.rectangle(marked, (x0 - 10, y0 - 10), (x1 + 10, y1 + 10), (44, 22, 171), 5, cv2.LINE_AA)   # BGR of the deck's red
    save("wide.jpg", marked, 90)
    b = max((b for b in best["boxes"] if b["person"] is not None), key=lambda b: b["box"][3] - b["box"][1])
    x0, y0, x1, y1 = b["box"]
    cx, cy, half = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 45
    crop = im[int(cy - half):int(cy + half), int(cx - half):int(cx + half)]
    save("wide_person.png", cv2.resize(crop, (540, 540), interpolation=cv2.INTER_NEAREST))
    data["wide"] = {"t": best["t"], "boxes": len(best["boxes"]), "box_h_px": round(y1 - y0, 1), "frame_px": [im.shape[1], im.shape[0]],
                    "crop_px": 2 * half, "altitude": best["pos"][2],
                    "crop_centre": [round(cx, 1), round(cy, 1)], "prior_track": frames[0]["tracks"][0][3]}
    looks = sorted(log["looks"], key=lambda e: e["t"])
    tgt = log["result"]["target"]
    pick = {"stranger": min((l for l in looks if l.get("z") is not None and l.get("person") != tgt), key=lambda l: abs(l["face_off_deg"] - 40)),
            "noface": next(l for l in looks if l.get("file") and l.get("z") is None),
            "match": max((l for l in looks if l.get("z") is not None and l.get("person") == tgt), key=lambda l: l["z"])}
    data["looks"] = {}
    for k, l in pick.items():
        z = cv2.imread(str(folder / "zoom" / l["file"]))
        save("zoom_%s.jpg" % k, cv2.resize(z, (560, 560), interpolation=cv2.INTER_AREA), 90)
        data["looks"][k] = {q: l.get(q) for q in ("t", "track", "z", "d_model", "ratio", "weight_before", "weight_after", "range_m", "face_off_deg")}
    save("reference.jpg", cv2.resize(cv2.imread(str(folder / "reference.png")), (560, 560), interpolation=cv2.INTER_AREA), 90)
    t4 = [l for l in looks if l.get("person") == tgt][3]["t"]          # the belief just after the fourth look at the missing person
    f4 = next(f for f in frames if f["t"] > t4)
    data["belief"] = {"t": f4["t"], "pi0": f4["pi0"], "unseen": f4["unseen"], "tracks": sorted((t[3] for t in f4["tracks"]), reverse=True)}
    data["all_looks"] = [{"t": l["t"], "z": l.get("z"), "target": l.get("person") == tgt, "scored": l.get("z") is not None} for l in looks]
    data["run"] = {"name": RUN, "result": {k: log["result"][k] for k in ("outcome", "time", "looks", "no_face", "people_looked", "n", "seed", "t_seen", "t_look", "looks_target", "path_m")},
                   "target_looks": [{q: l.get(q) for q in ("t", "z", "d_model", "weight_before", "weight_after")} for l in looks if l.get("person") == tgt]}


def cones():
    """What one look is worth from every legal hover point round a walking person (the report's Fig. cone, no text)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("blue", ["#ffffff", "#cfe3f5", "#4f9bd6", "#0070c0", "#003c68"])
    info = S.Info(P)
    z, speed, pi = 20.0, 1.4, P.pi0
    x = np.arange(-165.0, 165.5, 1.0)
    X, Y = np.meshgrid(x, x)
    c = np.stack([X, Y, np.full_like(X, z)], -1)
    r, al, el, g = S.look_geometry(c, np.zeros(X.shape + (2,)), 0.0, P)
    data["cone"] = {"extent_m": 165.0, "keep_out": P.keep_out, "look_range": P.look_range, "altitude": z, "speed": speed, "pi": pi, "d0": P.d0}
    for key, cond in (("midday", Conditions()), ("dusk_wind", Conditions("dusk", 10000.0, 10.0))):
        d, pf = S.d_prime(r, al, el, speed, cond, P)
        legal = (g >= P.keep_out) & (g <= P.look_range)
        v = np.where(legal, info.look(pi, d, pf), np.nan)
        fig = plt.figure(figsize=(4, 4), dpi=200)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.imshow(v, extent=(-165, 165, -165, 165), origin="lower", cmap=cmap, vmin=0.0, vmax=0.5, interpolation="nearest")
        ax.contour(x, x, np.where(legal, d, np.nan), levels=[P.d0], colors=["#000000"], linewidths=[2.2])
        t = np.linspace(0.0, 2.0 * np.pi, 400)
        for rad in (P.keep_out, P.look_range):
            ax.plot(rad * np.cos(t), rad * np.sin(t), color="#767171", lw=1.2, ls=(0, (5, 4)))
        ax.annotate("", xy=(26.0, 0.0), xytext=(0.0, 0.0), arrowprops=dict(arrowstyle="-|>", color="#ab162c", lw=2.4, mutation_scale=16))
        ax.plot([0.0], [0.0], "o", ms=8, color="#ab162c")
        ax.set_xlim(-165, 165)
        ax.set_ylim(-165, 165)
        ax.axis("off")
        fig.savefig(OUT / ("cone_%s.png" % key), dpi=200, facecolor="white")
        plt.close(fig)
        ok = legal & (d >= P.d0)
        data["cone"][key] = {"best_d": round(float(np.nanmax(np.where(legal, d, np.nan))), 2), "area_m2": int(ok.sum())}


def experiments():
    """Step curves of 'right person named by time t' for the four planners, and each condition's row."""
    an = json.loads((REP / "figures" / "analysis.json").read_text())
    data["experiments"], data["paired"], data["cdf"] = an["experiments"], an["paired"], {}
    data["time"] = {k: an["time"][k] for k in ("looking_bound_s", "sizes", "informed")}
    data["look"] = {k: an["look"][k] for k in ("l_max", "k_min", "new_track_odds")}
    data["cone_table"] = an["cone"]
    for key, name in (("info", "size_16"), ("nopredict", "planner_nopredict"), ("nearest", "planner_nearest"), ("route", "planner_route")):
        runs = MF.runs_of(name)
        there = [r for r in runs if r["target"] is not None]
        t = np.sort([r["time"] for r in there if r["outcome"] == "right"])
        data["cdf"][key] = {"t": [float(v) for v in t], "n": len(there)}


def loop():
    """Each planned search with the renderer in the loop against the Python tier's draws on the same crowd."""
    py = json.loads((REP / "figures" / "loop_python.json").read_text())
    rows = []
    for f in sorted((SIM / "data" / "closed_loop").glob("n16_s00*_info.json")):
        log = json.loads(f.read_text())
        res, cond = log["result"], log["conditions"]
        draws = py.get(f.stem, {}).get("draws", [])
        right = np.array([d[1] for d in draws if d[0] == "right"])
        rows.append({"seed": res["seed"], "present": res["target"] is not None, "light": cond["light"], "visibility": cond["visibility"],
                     "outcome": res["outcome"], "time": res["time"], "looks": res["looks"],
                     "py_n": len(draws), "py_right": int(len(right)),
                     "py_p10": float(np.percentile(right, 10)) if len(right) else None,
                     "py_p50": float(np.median(right)) if len(right) else None,
                     "py_p90": float(np.percentile(right, 90)) if len(right) else None})
    data["loop"] = sorted(rows, key=lambda r: r["seed"])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for step in (island, yaw_strip, search_frames, cones, experiments, loop):
        step()
        print("done:", step.__name__, flush=True)
    (OUT / "data.json").write_text(json.dumps(data, indent=1))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
