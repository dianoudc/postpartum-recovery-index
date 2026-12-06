import numpy as np, pandas as pd, statsmodels.formula.api as smf, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
n = pd.read_csv("stanford_nights.csv").merge(pd.read_csv("stanford_files.csv")[["file", "start"]], on="file")
n = n[n.ga.notna()]; n["ga_night"] = n.ga + (pd.to_datetime(n.night) - pd.to_datetime(n.start).dt.normalize()).dt.days / 7
n = n[(n.ga_night >= 4) & (n.ga_night < 40)]
n["bin"] = (n.ga_night // 4 * 4).astype(int)
multi = n.groupby("pid").bin.nunique(); n = n[n.pid.isin(multi[multi >= 2].index)]
md = smf.mixedlm("tst_min ~ C(bin, Treatment(8))", n, groups=n.pid).fit()
ci = md.conf_int(); rows = [(8, 0, 0, 0)]
for k in md.params.index:
    if "bin" in k:
        b = int(k.split("T.")[-1].rstrip("]")); rows.append((b, md.params[k], ci.loc[k, 0], ci.loc[k, 1]))
r = pd.DataFrame(rows, columns=["bin", "est", "lo", "hi"]).sort_values("bin"); r["mid"] = r.bin + 2
cnt = n.groupby("bin").pid.nunique(); r["people"] = r.bin.map(cnt); r.to_csv("stanford_tst_by_ga_bin.csv", index=False)
fig, ax = plt.subplots(figsize=(7, 4), dpi=150)
ax.axhline(0, color="#999", lw=0.8)
ax.errorbar(r.mid, r.est, yerr=[r.est - r.lo, r.hi - r.est], fmt="o-", color="#257de0", lw=2, ms=6, capsize=3,
            label="Stanford actigraphy, mixed model (95% CI)")
ax.set_xlabel("Gestational age (weeks)"); ax.set_ylabel("Sleep vs weeks 8-11 (min/night)")
ax.set_title("Sleep across pregnancy, within-person change", loc="left", fontsize=11)
ax.legend(frameon=False, fontsize=8, loc="lower left"); ax.spines[["top", "right"]].set_visible(False)
ax.text(1.0, -0.2, f"Real data: {n.pid.nunique()} people with recordings in 2+ windows, {len(n):,} nights. Ravindra et al., Zenodo 7689724 (CC BY 4.0).",
        transform=ax.transAxes, ha="right", fontsize=6.5, color="#555")
fig.tight_layout(); fig.savefig("fig_stanford_sleep_ga_real.png"); print(r.round(1).to_string())
