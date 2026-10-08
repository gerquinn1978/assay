#!/usr/bin/env python3
"""
reblind_ripple.py — every published Review A figure that depends on Gemini's same-model
first-pass scores, computed twice: from the first-pass scores (original) and with the
re-blind scores substituted for the 22 flagged dashboards (Appendix D section D.5).

The re-blind pass is the correct source: the first-pass reviews of those dashboards saw
HTML that still named the cited experts. Run from this directory:

    python reblind_ripple.py [path/to/whitepaper-experiment-results.html]

Writes reblind_ripple.json (original vs substituted for each figure). When a whitepaper
path is given, it also maps every point of the whitepaper's Figure 7 scatter data back to
its dashboard through the original scores, and emits the substituted arrays in the same
order, failing if any point does not map to exactly one dashboard.
"""

import json
import os
import re
import sys

import krippendorff
import numpy as np
import pandas as pd

import ch15_stats as c

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "reblind_ripple.json")
GROUPS = ["G1", "G2", "G3"]


def load(producer, reviewer, condition, sub):
    rd = c.pairing_dir(producer, reviewer)
    df = c.load_scores(rd, condition, reblind_substitute=sub)
    df["true"] = df["artefact"].map(c.deanon_map(rd))
    df["rev"] = reviewer
    return df


def figures(sub):
    f = {}
    # Book Figure 15.1, Review A: one line per reviewer family, pooled over producers.
    f["fig15_1_reviewA"] = {}
    for rev in c.VENDORS:
        df = pd.concat([load(p, rev, "A", sub) for p in c.VENDORS])
        pdm = df.groupby(["true", "group"], as_index=False)["overall"].mean()
        f["fig15_1_reviewA"][c.VENDOR_MODEL[rev]] = {
            g: round(float(pdm[pdm.group == g]["overall"].mean()), 3) for g in GROUPS}
    # Whitepaper Table 1 (A side), Table 5, Table 7 full-panel alpha: per producer.
    f["wp_table1_A"], f["wp_table5_shift"], f["wp_table7_fullpanel_A"] = {}, {}, {}
    pooled = {g: [] for g in GROUPS}
    for prod in c.VENDORS:
        a = pd.concat([load(prod, r, "A", sub) for r in c.VENDORS])
        b = pd.concat([load(prod, r, "B", sub) for r in c.VENDORS])
        ma, mb = a.groupby("group")["overall"].mean(), b.groupby("group")["overall"].mean()
        name = c.VENDOR_MODEL[prod]
        f["wp_table1_A"][name] = {g: round(float(ma[g]), 3) for g in GROUPS}
        f["wp_table5_shift"][name] = {g: round(float(mb[g] - ma[g]), 3) for g in GROUPS}
        for g in GROUPS:
            pooled[g] += list(a[a.group == g]["overall"])
        a["rater"] = a["rev"] + a["reviewer"].astype(str)
        piv = a.pivot_table(index="rater", columns="true", values="overall")
        f["wp_table7_fullpanel_A"][name] = round(float(krippendorff.alpha(
            reliability_data=piv.values, level_of_measurement="interval")), 3)
    f["wp_table1_A"]["All pooled"] = {g: round(float(np.mean(v)), 3) for g, v in pooled.items()}
    # Whitepaper Table 7 within-model alpha, Review A: self-review and all reviewed.
    f["wp_table7_within_A"] = {}
    for rev in c.VENDORS:
        f["wp_table7_within_A"][c.VENDOR_MODEL[rev]] = {
            "self": round(float(within_alpha(rev, sub, self_only=True)), 3),
            "all": round(float(within_alpha(rev, sub, self_only=False)), 3)}
    return f


def within_alpha(rev, sub, self_only):
    rows = []
    for prod in ([rev] if self_only else c.VENDORS):
        df = load(prod, rev, "A", sub)
        df["unit"] = prod + ":" + df["true"]
        rows.append(df)
    df = pd.concat(rows)
    piv = df.pivot_table(index="reviewer", columns="unit", values="overall")
    return krippendorff.alpha(reliability_data=piv.values, level_of_measurement="interval")


def per_dashboard_pairs(sub):
    """{(producer, true, group): (A mean over 9 reviews, B mean over 9 reviews)}"""
    out = {}
    for prod in c.VENDORS:
        a = pd.concat([load(prod, r, "A", sub) for r in c.VENDORS])
        b = pd.concat([load(prod, r, "B", sub) for r in c.VENDORS])
        ma = a.groupby(["true", "group"])["overall"].mean()
        mb = b.groupby(["true", "group"])["overall"].mean()
        for k in ma.index:
            out[(prod,) + k] = (round(float(ma[k]), 2), round(float(mb[k]), 2))
    return out


def scatter(wp_path):
    html = open(wp_path).read()
    block = html[html.index("getElementById('scatter-chart')"):]
    orig, new = per_dashboard_pairs(False), per_dashboard_pairs(True)
    result = {}
    for key, g in (("g1", "G1"), ("g2", "G2"), ("g3", "G3")):
        arr = json.loads(re.search(key + r": (\[\[.*?\]\])", block).group(1))
        mapped = []
        for pt in arr:
            hits = [k for k, v in orig.items() if k[2] == g and list(v) == pt]
            if not hits:  # already corrected: the point holds its substituted value
                hits = [k for k, v in new.items() if k[2] == g and list(v) == pt]
                if len(set(orig[h] for h in hits)) != 1:
                    raise SystemExit(f"scatter point {pt} in {key} maps to {len(hits)} dashboards")
                mapped.append(list(new[hits[0]]))
                continue
            if len(set(orig[h] for h in hits)) != 1 or not hits:
                raise SystemExit(f"scatter point {pt} in {key} maps to {len(hits)} dashboards")
            # identical points are interchangeable only if their substituted values agree too
            if len(set(new[h] for h in hits)) != 1:
                raise SystemExit(f"scatter point {pt} in {key} is ambiguous after substitution")
            mapped.append(list(new[hits[0]]))
        result[key] = {"original": arr, "substituted": mapped,
                       "changed": sum(1 for a, b in zip(arr, mapped) if a != b)}
    return result


def main():
    res = {"original": figures(False), "substituted": figures(True)}
    if len(sys.argv) > 1:
        res["wp_figure7_scatter"] = scatter(sys.argv[1])
    json.dump(res, open(OUT, "w"), indent=1)
    o, s = res["original"], res["substituted"]

    def walk(a, b, path=""):
        if isinstance(a, dict):
            for k in a:
                walk(a[k], b[k], f"{path}/{k}")
        elif a != b:
            print(f"{path}: {a} -> {b}")
    walk(o, s)
    if "wp_figure7_scatter" in res:
        for k, v in res["wp_figure7_scatter"].items():
            print(f"/wp_figure7_scatter/{k}: {v['changed']} points change")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
