"""Parse Stanford MotionWare (.mtn) actigraphy files (Ravindra et al., Zenodo 7689724, CC BY 4.0)
into nightly sleep estimates. Untrusted input: parsed with regex only, no code executed.
Sleep/wake: Actiware-style 60-s epoch weighting, weighted count = 0.04c[-2]+0.2c[-1]+c+0.2c[+1]+0.04c[+2],
wake if > 10 (MW8 counts run lower than Actiwatch; 40 merged whole evenings into sleep).
Main sleep = longest sleep block in a noon-to-noon window after
merging wake gaps <= 15 min; keep blocks 3-14 h with some movement (>= 2% non-zero minutes), and only nights where the watch was\nclearly worn (>= 50% non-zero minutes from noon to 8 pm) on the day before and the day after."""
import re, sys, os, glob, json
import numpy as np, pandas as pd
from multiprocessing import Pool

THR = float(os.environ.get("SLEEP_THR", 10))
GAP = int(os.environ.get("SLEEP_GAP", 15))
RX_START = re.compile(r"<name>=StartTime</name><content>([^<]+)</content>")
RX_CH = re.compile(r"<channel><name>motion</name><units>[^<]*</units><epoch>(\d+)</epoch><offset>(-?\d+)</offset><data encoding=\"text\">([^<]*)</data>", re.S)
RX_ID = re.compile(r"^(\d+)")
RX_GA = re.compile(r"G[Aa]?\s*\(?\s*(\d+)")

def runs(mask):
    """start, end (exclusive) of True runs"""
    m = np.concatenate([[0], mask.astype(int), [0]])
    d = np.diff(m)
    return np.where(d == 1)[0], np.where(d == -1)[0]

def parse(path):
    name = os.path.basename(path)
    out = {"file": name, "pid": None, "ga": None, "status": "ok", "nights": []}
    mi, mg = RX_ID.match(name), RX_GA.search(name.split("_", 1)[-1] if "_" in name else name[4:])
    out["pid"] = mi.group(1) if mi else None
    out["ga"] = int(mg.group(1)) if mg and "_W" not in name else None
    try:
        txt = open(path, encoding="utf-8-sig", errors="replace").read()
    except Exception as e:
        out["status"] = f"read error {e}"; return out
    s, c = RX_START.search(txt), RX_CH.search(txt)
    if not s or not c:
        out["status"] = "no motion channel"; return out
    epoch, offset = int(c.group(1)), int(c.group(2))
    if not c.group(3).strip():
        out["status"] = "empty"; return out
    if epoch != 60:
        out["status"] = f"epoch {epoch}"; return out
    x = np.array([float(v) for v in c.group(3).replace("\n", "").replace("\r", "").split(",") if v.strip() != ""])
    if len(x) < 1440:
        out["status"] = "under 1 day"; return out
    t0 = pd.Timestamp(s.group(1)) + pd.Timedelta(seconds=offset)
    out["days_recorded"] = len(x) / 1440
    out["start"] = str(t0)
    w = np.convolve(np.pad(x, 2, mode="edge"), [0.04, 0.2, 1, 0.2, 0.04], mode="valid")
    sleep = w <= THR
    nz = x > 0
    tmin = (t0 - t0.normalize()).total_seconds() / 60          # minute-of-day of first epoch
    first_noon = int((720 - tmin) % 1440)
    for a in range(first_noon, len(x) - 1440 + 1, 1440):
        seg_s, seg_x = sleep[a:a + 1440].copy(), x[a:a + 1440]
        # worn: >= 50% non-zero minutes from noon to 8 pm on the day before AND the day after the night
        if a + 1440 + 480 > len(x) or nz[a:a + 480].mean() < 0.5 or nz[a + 1440:a + 1440 + 480].mean() < 0.5:
            continue
        # merge wake gaps <= 30 min inside sleep
        ws, we = runs(~seg_s)
        for i, j in zip(ws, we):
            if i > 0 and j < 1440 and j - i <= GAP:
                seg_s[i:j] = True
        ss, se = runs(seg_s)
        if not len(ss):
            continue
        k = np.argmax(se - ss); i, j = ss[k], se[k]
        dur = j - i
        if dur < 180 or dur > 840 or nz[a + i:a + j].mean() < 0.02:
            continue
        tst = int((sleep[a + i:a + j]).sum())
        night = (t0 + pd.Timedelta(minutes=a)).normalize()   # date of the evening
        onset_h = (tmin + a + i) / 60 % 24
        out["nights"].append({"night": str(night.date()), "period_min": int(dur), "tst_min": tst,
                              "onset_h": round(onset_h, 2), "day_counts": float(seg_x.sum())})
    return out

if __name__ == "__main__":
    files = sorted(glob.glob(os.path.join(sys.argv[1], "*.mtn")))
    with Pool(8) as p:
        res = p.map(parse, files, chunksize=8)
    rows, meta = [], []
    for r in res:
        meta.append({k: v for k, v in r.items() if k != "nights"} | {"n_nights": len(r["nights"])})
        for n in r["nights"]:
            rows.append({"pid": r["pid"], "ga": r["ga"], "file": r["file"], **n})
    pd.DataFrame(rows).to_csv(sys.argv[2] + "_nights.csv", index=False)
    pd.DataFrame(meta).to_csv(sys.argv[2] + "_files.csv", index=False)
    print(len(files), "files", len(rows), "nights")
