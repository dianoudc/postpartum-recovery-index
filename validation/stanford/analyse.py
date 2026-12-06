"""Open Stanford pregnancy dataset: night-to-night sleep variability and change across pregnancy."""
import json, numpy as np, pandas as pd, statsmodels.formula.api as smf
import sys
P = sys.argv[1] if len(sys.argv) > 1 else "stanford"
n = pd.read_csv(P + "_nights.csv"); m = pd.read_csv(P + "_files.csv")
n = n.merge(m[["file", "start"]], on="file")
n["night"] = pd.to_datetime(n.night); n["start"] = pd.to_datetime(n.start).dt.normalize()
n = n[n.ga.notna()]
n["ga_night"] = n.ga + (n.night - n.start).dt.days / 7
n = n[(n.ga_night >= 4) & (n.ga_night < 42)]
out = {"people": int(n.pid.nunique()), "recordings": int(n.file.nunique()), "nights": int(len(n)),
       "tst_median_min": float(n.tst_min.median()), "period_median_min": float(n.period_min.median())}
# 1 night-to-night SD within a recording (>= 7 nights), after removing a linear trend
sds, pairs = [], []
for f, g in n.groupby("file"):
    if len(g) < 7: continue
    g = g.sort_values("night"); t = (g.night - g.night.iloc[0]).dt.days.values
    r = g.tst_min.values - np.polyval(np.polyfit(t, g.tst_min.values, 1), t)
    sds.append(r.std(ddof=2))
    consec = np.diff(t) == 1
    pairs += list(zip(r[:-1][consec], r[1:][consec]))
sds = np.array(sds); pairs = np.array(pairs)
out["within_recording_sd_min"] = {"n_recordings": int(len(sds)), "q25": float(np.percentile(sds, 25)),
                                   "median": float(np.median(sds)), "q75": float(np.percentile(sds, 75))}
out["lag1_autocorr"] = {"n_pairs": int(len(pairs)), "r": float(np.corrcoef(pairs.T)[0, 1])}
# 2 within-person change across gestation (mixed model, random intercept per person)
n["tri"] = pd.cut(n.ga_night, [0, 14, 28, 42], labels=["T1", "T2", "T3"], right=False)
multi = n.groupby("pid").tri.nunique(); n2 = n[n.pid.isin(multi[multi >= 2].index)]
md = smf.mixedlm("tst_min ~ C(tri, Treatment('T1'))", n2, groups=n2.pid).fit()
out["mixed_model_tri"] = {"people_with_2plus_trimesters": int(n2.pid.nunique()), "nights": int(len(n2)),
    **{k.split("[")[-1].rstrip("]"): [float(md.params[k]), float(md.conf_int().loc[k, 0]), float(md.conf_int().loc[k, 1])]
       for k in md.params.index if "tri" in k}}
md2 = smf.mixedlm("tst_min ~ ga_night", n2, groups=n2.pid).fit()
out["slope_min_per_week"] = [float(md2.params.ga_night), *map(float, md2.conf_int().loc["ga_night"])]
# by GA week, cohort medians (for a figure)
wk = n.assign(w=n.ga_night.astype(int)).groupby("w").agg(nights=("tst_min", "size"), people=("pid", "nunique"),
      tst_median=("tst_min", "median"), q25=("tst_min", lambda v: v.quantile(.25)), q75=("tst_min", lambda v: v.quantile(.75)))
wk.to_csv(P + "_by_ga_week.csv")
json.dump(out, open(P + "_summary.json", "w"), indent=1)
print(json.dumps(out, indent=1))
