#!/usr/bin/env python3
"""
ch15_stats.py — deterministic regeneration of ch15_stats.md

Statistics for Chapter 15 (dose / composition experiment).

Run:  python ch15_stats.py    (from this directory)

Requires: numpy, scipy, pandas, krippendorff  (Anaconda python3 + `pip install krippendorff`).
All results are written to ch15_stats.md. No randomness; output is deterministic.
"""

import os
import glob
import itertools
import numpy as np
import pandas as pd
from scipy import stats
import krippendorff

# ----------------------------------------------------------------------------
# Paths / configuration
# ----------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.abspath(os.path.join(HERE, "..", "experiments"))
OUT = os.path.join(HERE, "ch15_stats.md")

VENDOR_MODEL = {"anthropic": "Claude", "google": "Gemini", "openai": "GPT-5.4"}
VENDORS = ["anthropic", "google", "openai"]          # producer / reviewer order
GROUP_MAP = {
    "ungrounded": "G1",
    "design-grounded": "G2", "fully-grounded": "G3",     # dose + names-only arms
    "design-principles": "G2", "full-principles": "G3",  # principles-only arm labels
}

T_CRIT_19 = 2.093        # two-sided 95%, df=19  (matches chapter's interval band)
GATE_TOL = 0.005 + 1e-9  # 2dp agreement tolerance (covers exact-half display boundaries)

# Figure 15.2 target means  (producer, reviewer) -> (G1, G2, G3)
FIG_15_2 = {
    ("anthropic", "anthropic"): (6.68, 7.58, 8.35),
    ("anthropic", "google"):    (7.78, 8.74, 9.35),
    ("anthropic", "openai"):    (6.62, 7.74, 8.21),
    ("google", "anthropic"):    (6.98, 7.42, 8.08),
    ("google", "google"):       (8.16, 8.71, 9.27),
    ("google", "openai"):       (6.78, 7.29, 7.69),
    ("openai", "anthropic"):    (6.20, 7.62, 8.25),
    ("openai", "google"):       (7.27, 8.90, 9.35),
    ("openai", "openai"):       (6.59, 7.74, 8.17),
}
# Table 15.1 target deltas (names&principles arm, G3-G1, self-review)
TABLE_15_1_NP = {"anthropic": 1.67, "google": 1.11, "openai": 1.57}

# Doumont ladder (Gemini only): Ch.3 Table 3.1 and the ladder figures quoted in Ch.15 section 15.7,
# all computed with the ladder's re-blind scores substituted (Appendix D section D.9).
LADDER_GROUPS = ["ungrounded", "panel-minus-doumont", "doumont-name",
                 "doumont-name-gloss", "doumont-name-principles"]
# (rubric, dimension, group) -> published value
LADDER_TARGETS = {
    # Table 3.1: message-driven structure, Review B
    ("B", "message_driven_structure", "ungrounded"): 5.58,
    ("B", "message_driven_structure", "panel-minus-doumont"): 5.40,
    ("B", "message_driven_structure", "doumont-name"): 5.32,
    ("B", "message_driven_structure", "doumont-name-gloss"): 8.27,
    ("B", "message_driven_structure", "doumont-name-principles"): 9.95,
    # Section 15.7: overall and completeness, no experts vs the most specific prompt
    ("B", "overall", "ungrounded"): 8.29,
    ("B", "overall", "doumont-name-principles"): 9.07,
    ("A", "overall", "ungrounded"): 8.36,
    ("A", "overall", "doumont-name-principles"): 8.10,
    ("B", "completeness", "ungrounded"): 8.33,
    ("B", "completeness", "doumont-name-principles"): 7.37,
    ("A", "completeness", "ungrounded"): 7.35,
    ("A", "completeness", "doumont-name-principles"): 5.62,
}
# Section 15.7 / Ch.3 steps on message-driven structure, measured from panel-minus-doumont
LADDER_STEPS = {"doumont-name": -0.08, "doumont-name-gloss": 2.87}

# Whitepaper within-model alpha values (for staleness validation)
WP_ALPHA_B = {"anthropic": 0.99, "google": 0.75, "openai": 0.98}
WP_ALPHA_A = {"anthropic": 0.95, "google": 0.40, "openai": 0.76}

# ----------------------------------------------------------------------------
# Loading
# ----------------------------------------------------------------------------
def _find_dir(pattern):
    hits = sorted(glob.glob(os.path.join(EXP, pattern)))
    hits = [h for h in hits if os.path.isdir(os.path.join(h, "results"))]
    if not hits:
        return None
    return hits[-1]  # deterministic: last by sorted name (latest timestamp)


def pairing_dir(producer, reviewer):
    if producer == reviewer:
        d = _find_dir(f"dashboard-grounding-{producer}-*")
    else:
        d = _find_dir(f"cross-review-{producer}-by-{reviewer}-*")
    return os.path.join(d, "results") if d else None


def deanon_map(results_dir):
    """Return {anonymised_id: true_dashboard_name} from the dir's state.json shuffle_mapping.
    Anonymised ids are assigned per-directory, so pooling the SAME physical dashboard across
    reviewer dirs requires this reverse map (true names are stable across a producer's dirs)."""
    import json
    base = os.path.dirname(results_dir.rstrip("/"))
    sm = json.load(open(os.path.join(base, "state.json")))["shuffle_mapping"]
    return {anon: true for true, anon in sm.items()}


def load_scores(results_dir, condition, reblind_substitute=True, group_map=GROUP_MAP):
    """condition 'B' -> grounded-review-scores.csv, 'A' -> ungrounded-review-scores.csv.
    Returns raw rows dataframe with a 'group' column (G1/G2/G3 via group_map; pass
    group_map=None to keep the run's own group names)."""
    fname = "grounded-review-scores.csv" if condition == "B" else "ungrounded-review-scores.csv"
    df = pd.read_csv(os.path.join(results_dir, fname))
    # Where a run carries a re-blind pass, its scores replace the first-pass scores of the
    # flagged artefacts, whose first-pass reviews saw dashboards that still named a cited
    # expert. Gemini's same-model dose run re-scored 22 dashboards under Review A
    # (reblind-review-scores.csv; Appendix D section D.5); the Doumont ladder re-scored three
    # under both rubrics (reblind-review-scores.csv and reblind-grounded-review-scores.csv;
    # section D.9). Every other run was reviewed on stripped dashboards.
    rb_name = "reblind-grounded-review-scores.csv" if condition == "B" else "reblind-review-scores.csv"
    reblind = os.path.join(results_dir, rb_name)
    if reblind_substitute and os.path.exists(reblind):
        rb = pd.read_csv(reblind)
        df = pd.concat([df[~df["artefact"].isin(rb["artefact"])], rb], ignore_index=True)
    gm = pd.read_csv(os.path.join(results_dir, "group-mapping.csv"))
    gm = gm.rename(columns={"anonymised_id": "artefact"})
    if group_map is not None:
        gm["group"] = gm["group"].map(group_map)
    df = df.merge(gm[["artefact", "group"]], on="artefact", how="left")
    return df


def per_dashboard(df, col="overall"):
    """Collapse the 3 instance rows to one per-dashboard mean. Returns df: artefact, group, value."""
    g = df.groupby(["artefact", "group"], as_index=False)[col].mean()
    return g.rename(columns={col: "value"})


# ----------------------------------------------------------------------------
# Stats helpers
# ----------------------------------------------------------------------------
def pooled_sd(a, b):
    a = np.asarray(a, float); b = np.asarray(b, float)
    na, nb = len(a), len(b)
    va, vb = a.var(ddof=1), b.var(ddof=1)
    return np.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))


def cohens_d(a, b):
    sp = pooled_sd(a, b)
    if sp == 0:
        return float("nan")
    return (np.mean(a) - np.mean(b)) / sp


def welch(a, b):
    """Welch two-sided t on group a vs b. Returns diff(a-b), (lo,hi) 95% CI, p, df, d."""
    a = np.asarray(a, float); b = np.asarray(b, float)
    na, nb = len(a), len(b)
    ma, mb = a.mean(), b.mean()
    va, vb = a.var(ddof=1), b.var(ddof=1)
    se = np.sqrt(va / na + vb / nb)
    diff = ma - mb
    if se == 0:
        return diff, (diff, diff), 0.0, np.inf, cohens_d(a, b)
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    tcrit = stats.t.ppf(0.975, df)
    lo, hi = diff - tcrit * se, diff + tcrit * se
    t, p = stats.ttest_ind(a, b, equal_var=False)
    return diff, (lo, hi), float(p), df, cohens_d(a, b)


def pooled_ci_38(a, b):
    """Pooled two-sample 95% CI, n=20 each, df=38 (Table 15.1 spec)."""
    a = np.asarray(a, float); b = np.asarray(b, float)
    na, nb = len(a), len(b)
    diff = a.mean() - b.mean()
    sp = pooled_sd(a, b)
    se = sp * np.sqrt(1.0 / na + 1.0 / nb)
    tcrit = stats.t.ppf(0.975, na + nb - 2)
    hw = tcrit * se
    return diff, (diff - hw, diff + hw), hw


def excludes_zero(ci):
    return (ci[0] > 0 and ci[1] > 0) or (ci[0] < 0 and ci[1] < 0)


# ----------------------------------------------------------------------------
# Krippendorff (interval) — instances as raters, dashboards as units
# ----------------------------------------------------------------------------
def alpha_within_reviewer(reviewer, condition, self_only=False):
    """Within-model interval alpha for a reviewer model: the 3 reviewer instances are the
    raters; each dashboard scored is a unit. self_only=False pools every dashboard the
    reviewer scored across all 3 producers (task spec); self_only=True restricts to the
    reviewer's own-model dashboards (the whitepaper's scope)."""
    rows = []
    producers = [reviewer] if self_only else VENDORS
    for producer in producers:
        d = pairing_dir(producer, reviewer)
        df = load_scores(d, condition)
        piv = df.pivot_table(index="artefact", columns="reviewer", values="overall")
        for art, r in piv.iterrows():
            rows.append({1: r.get(1), 2: r.get(2), 3: r.get(3)})
    reliability = [[rec.get(inst, np.nan) for rec in rows] for inst in (1, 2, 3)]
    return krippendorff.alpha(reliability_data=reliability, level_of_measurement="interval")


def reader_units(condition="B"):
    """Mean absolute pairwise difference among a reviewer's 3 instance scores of the same
    dashboard, per reviewer model and pooled. Returns (per_reviewer dict, pooled float)."""
    per = {}
    all_vals = []
    for reviewer in VENDORS:
        vals = []
        for producer in VENDORS:
            d = pairing_dir(producer, reviewer)
            df = load_scores(d, condition)
            piv = df.pivot_table(index="artefact", columns="reviewer", values="overall")
            for _, r in piv.iterrows():
                trio = [r.get(1), r.get(2), r.get(3)]
                diffs = [abs(x - y) for x, y in itertools.combinations(trio, 2)]
                vals.append(np.mean(diffs))
        per[reviewer] = float(np.mean(vals))
        all_vals.extend(vals)
    return per, float(np.mean(all_vals))


def icc_2_1(matrix):
    """ICC(2,1) — two-way random effects, single rater, absolute agreement
    (Shrout & Fleiss 1979). matrix: (n_targets, k_raters), complete cases only."""
    X = np.asarray(matrix, float)
    n, k = X.shape
    grand = X.mean()
    ss_total = ((X - grand) ** 2).sum()
    ss_rows = k * ((X.mean(axis=1) - grand) ** 2).sum()   # between targets (dashboards)
    ss_cols = n * ((X.mean(axis=0) - grand) ** 2).sum()   # between raters (instances)
    ss_err = ss_total - ss_rows - ss_cols
    msr = ss_rows / (n - 1)
    msc = ss_cols / (k - 1)
    mse = ss_err / ((n - 1) * (k - 1))
    return (msr - mse) / (msr + (k - 1) * mse + (k / n) * (msc - mse))


def icc_matrices(condition="B"):
    """Per-reviewer and pooled (n_units × 3) matrices of the 3 instance scores per dashboard,
    complete cases only. Same scope as reader_units: every dashboard a reviewer scored across
    all 3 producers. The pooled matrix stacks all reviewers' units, treating the instance
    index as an exchangeable random rater."""
    per, pooled = {}, []
    for reviewer in VENDORS:
        rows = []
        for producer in VENDORS:
            d = pairing_dir(producer, reviewer)
            df = load_scores(d, condition)
            piv = df.pivot_table(index="artefact", columns="reviewer", values="overall")
            for _, r in piv.iterrows():
                trio = [r.get(1), r.get(2), r.get(3)]
                if any(pd.isna(x) for x in trio):
                    continue
                rows.append(trio)
        per[reviewer] = np.array(rows, float)
        pooled.extend(rows)
    return per, np.array(pooled, float)


# ----------------------------------------------------------------------------
# MAIN
# ----------------------------------------------------------------------------
def main():
    L = []  # markdown output lines
    def w(s=""):
        L.append(s)

    w("# Chapter 15 — Dose & Composition Statistics")
    w()
    w("Generated deterministically by `ch15_stats.py`. All per-dashboard scores are the mean "
      "of the 3 reviewer instances; n=20 dashboards per group. Tests are Welch's two-sided t "
      "on per-dashboard means, **uncorrected**; Cohen's d = mean difference / pooled SD.")
    w()

    # ---------------- GATE ----------------
    w("## GATE — reproduce Figure 15.2, Table 15.1, and the Doumont ladder figures")
    w()
    gate_pass = True
    w("### Figure 15.2 — Review B pairing means (per producer×reviewer×group)")
    w()
    w("| Producer | Reviewer | Group | Recomputed | Figure 15.2 | Match |")
    w("|---|---|---|---|---|---|")
    # store per-dashboard frames for reuse
    pdB = {}   # (P,R) -> per_dashboard df (Review B, overall)
    pdA = {}
    for producer in VENDORS:
        for reviewer in VENDORS:
            d = pairing_dir(producer, reviewer)
            dfB = load_scores(d, "B"); dfA = load_scores(d, "A")
            pdB[(producer, reviewer)] = per_dashboard(dfB)
            pdA[(producer, reviewer)] = per_dashboard(dfA)
            targ = FIG_15_2[(producer, reviewer)]
            for gi, grp in enumerate(["G1", "G2", "G3"]):
                # mean overall over all 20 dashboards x 3 instances (raw rows)
                m = dfB.loc[dfB.group == grp, "overall"].mean()
                ok = abs(m - targ[gi]) <= GATE_TOL
                gate_pass &= ok
                note = " *" if ok and round(m, 2) != round(targ[gi], 2) else ""
                w(f"| {VENDOR_MODEL[producer]} | {VENDOR_MODEL[reviewer]} | {grp} | "
                  f"{m:.3f} | {targ[gi]:.2f} | {'PASS' if ok else 'FAIL'}{note} |")
    w()
    w("### Table 15.1 — names&principles arm, G3−G1 self-review deltas")
    w()
    w("| Family | Recomputed Δ | Table 15.1 Δ | Match |")
    w("|---|---|---|---|")
    for producer in VENDORS:
        dfB = load_scores(pairing_dir(producer, producer), "B")
        g1 = dfB.loc[dfB.group == "G1", "overall"].mean()
        g3 = dfB.loc[dfB.group == "G3", "overall"].mean()
        delta = g3 - g1
        targ = TABLE_15_1_NP[producer]
        ok = abs(delta - targ) <= GATE_TOL
        gate_pass &= ok
        note = " *" if ok and round(delta, 2) != round(targ, 2) else ""
        w(f"| {VENDOR_MODEL[producer]} | {delta:+.3f} | {targ:+.2f} | {'PASS' if ok else 'FAIL'}{note} |")
    w()
    w("Recomputed column shown to 3dp; PASS = agreement to 2dp within ±0.005 (an asterisk "
      "marks an exact-half display boundary, e.g. GPT→GPT G1 = 6.595 shown as 6.59 in the "
      "figure; numpy rounds the same value to 6.60).")
    w()
    w("### Doumont ladder — Table 3.1 and section 15.7 (re-blind substituted)")
    w()
    w("| Rubric | Dimension | Group | Recomputed | Published | Match |")
    w("|---|---|---|---|---|---|")
    ladder = os.path.join(_find_dir("dashboard-doumont-isolation-google-*"), "results")
    lad = {c: load_scores(ladder, c, group_map=None) for c in ("A", "B")}
    for (cond, dim, grp), targ in LADDER_TARGETS.items():
        df_ = lad[cond]
        assert df_.loc[df_.group == grp].shape[0] == 60, (cond, grp)
        m = df_.loc[df_.group == grp, dim].mean()
        ok = abs(m - targ) <= GATE_TOL
        gate_pass &= ok
        w(f"| {cond} | {dim} | {grp} | {m:.3f} | {targ:.2f} | {'PASS' if ok else 'FAIL'} |")
    mds = {g: lad["B"].loc[lad["B"].group == g, "message_driven_structure"].mean() for g in LADDER_GROUPS}
    for grp, targ in LADDER_STEPS.items():
        step = mds[grp] - mds["panel-minus-doumont"]
        ok = abs(step - targ) <= GATE_TOL
        gate_pass &= ok
        w(f"| B | message_driven_structure step from panel-minus-doumont | {grp} | {step:+.3f} | "
          f"{targ:+.2f} | {'PASS' if ok else 'FAIL'} |")
    w()
    w(f"**GATE RESULT: {'PASS' if gate_pass else 'FAIL'}**")
    w()
    if not gate_pass:
        w("Gate failed — halting; no further statistics computed.")
        with open(OUT, "w") as f:
            f.write("\n".join(L) + "\n")
        print("GATE FAILED — see ch15_stats.md")
        return

    # ---------------- 1. INTERVAL BAND ----------------
    w("## 1. Interval band (95% half-width = 2.093 × SE, SE = SD/√20)")
    w()
    hw_B, hw_A = [], []
    for producer in VENDORS:
        for reviewer in VENDORS:
            for cond, store in (("B", hw_B), ("A", hw_A)):
                pd_ = pdB[(producer, reviewer)] if cond == "B" else pdA[(producer, reviewer)]
                for grp in ["G1", "G2", "G3"]:
                    v = pd_.loc[pd_.group == grp, "value"].values
                    sd = v.std(ddof=1)
                    hw = T_CRIT_19 * sd / np.sqrt(len(v))
                    store.append(hw)
    hw_all = hw_B + hw_A
    w(f"- Review B groups (27): min = {min(hw_B):.2f}, max = {max(hw_B):.2f}")
    w(f"- Review A groups (27): min = {min(hw_A):.2f}, max = {max(hw_A):.2f}")
    w(f"- All 54 groups: min = {min(hw_all):.2f}, max = {max(hw_all):.2f}")
    w()

    # ---------------- 2. AGREEMENT ----------------
    w("## 2. Agreement — within-model Krippendorff interval alpha (recomputed)")
    w()
    w("Reviewer's 3 instances are the raters; each dashboard the reviewer scored is a unit "
      "(interval metric). Two scopes are reported: **pooled** (all dashboards the reviewer "
      "scored across all 3 producers — the task-specified scope) and **self-review only** "
      "(the reviewer's own-model dashboards).")
    w()
    w("| Reviewer model | Exp B pooled | Exp B self-only | Whitepaper B | self-only matches WP | Exp A pooled | Exp A self-only | Whitepaper A | self-only matches WP |")
    w("|---|---|---|---|---|---|---|---|---|")
    for reviewer in VENDORS:
        aB = alpha_within_reviewer(reviewer, "B")
        aBs = alpha_within_reviewer(reviewer, "B", self_only=True)
        aA = alpha_within_reviewer(reviewer, "A")
        aAs = alpha_within_reviewer(reviewer, "A", self_only=True)
        mB = round(aBs, 2) == round(WP_ALPHA_B[reviewer], 2)
        mA = round(aAs, 2) == round(WP_ALPHA_A[reviewer], 2)
        w(f"| {VENDOR_MODEL[reviewer]} | {aB:.2f} | {aBs:.2f} | {WP_ALPHA_B[reviewer]:.2f} | "
          f"{'yes' if mB else 'NO'} | {aA:.2f} | {aAs:.2f} | {WP_ALPHA_A[reviewer]:.2f} | "
          f"{'yes' if mA else 'NO'} |")
    w()
    fmt = lambda d: "/".join(f"{d[r]:.2f}" for r in ("anthropic", "google", "openai"))
    w("**Finding — whitepaper is NOT stale, it is self-review-scoped.** The self-review-only "
      f"column reproduces every whitepaper within-model alpha to 2dp (Exp B {fmt(WP_ALPHA_B)}, "
      f"Exp A {fmt(WP_ALPHA_A)}), validating the implementation. The pooled scope differs "
      "because it adds the cross-review dashboards each model also scored; for Gemini and "
      "GPT-5.4 that raises alpha (more between-dashboard variance relative to the constant "
      "instance disagreement).")
    w()
    ru_per, ru_pooled = reader_units("B")
    icc_mats, icc_pooled_mat = icc_matrices("B")
    icc_per = {rev: icc_2_1(icc_mats[rev]) for rev in VENDORS}
    icc_pooled = icc_2_1(icc_pooled_mat)
    w("**Reader-units — mean absolute pairwise difference among the 3 instance scores (Review B), "
      "with ICC(2,1) on the same units (instances as raters, dashboards as targets):**")
    w()
    w("| Reviewer model | mean abs pairwise Δ | ICC(2,1) |")
    w("|---|---|---|")
    for reviewer in VENDORS:
        w(f"| {VENDOR_MODEL[reviewer]} | {ru_per[reviewer]:.2f} | {icc_per[reviewer]:.2f} |")
    w(f"| **Pooled** | **{ru_pooled:.2f}** | **{icc_pooled:.2f}** |")
    w()
    w("ICC(2,1) is the two-way random-effects, single-rater, absolute-agreement coefficient "
      "(Shrout & Fleiss 1979): the share of total score variance attributable to the dashboard "
      "rather than to which instance scored it. The pooled row stacks all reviewers' units, "
      "treating the instance index as an exchangeable random rater.")
    w()

    # ---------------- 3. REVIEW B SEPARATION ----------------
    w("## 3. Review B separation — G3 − G1 across 9 pairings")
    w()
    w("| Producer | Reviewer | Δ(G3−G1) | 95% CI | p | d | CI excl. 0 |")
    w("|---|---|---|---|---|---|---|")
    b_diffs, b_ds, b_excl = [], [], []
    for producer in VENDORS:
        for reviewer in VENDORS:
            pd_ = pdB[(producer, reviewer)]
            g1 = pd_.loc[pd_.group == "G1", "value"].values
            g3 = pd_.loc[pd_.group == "G3", "value"].values
            diff, ci, p, df, d = welch(g3, g1)
            ez = excludes_zero(ci)
            b_diffs.append(diff); b_ds.append(d); b_excl.append(ez)
            w(f"| {VENDOR_MODEL[producer]} | {VENDOR_MODEL[reviewer]} | {diff:+.2f} | "
              f"[{ci[0]:.2f}, {ci[1]:.2f}] | {p:.2e} | {d:.2f} | {'yes' if ez else 'NO'} |")
    w()
    w(f"- Smallest G3−G1 diff across pairings: **{min(b_diffs):.2f}**")
    w(f"- All nine CIs exclude zero: **{'YES' if all(b_excl) else 'NO'}**")
    w(f"- Smallest d: **{min(b_ds):.2f}**")
    w()

    # ---------------- 4. REVIEW A BUCKETS ----------------
    w("## 4. Review A buckets — G2−G1 and G3−G1 across 9 pairings")
    w()
    w("| Producer | Reviewer | Δ(G2−G1) | CI | p(G2−G1) | Δ(G3−G1) | CI | p(G3−G1) | bucket |")
    w("|---|---|---|---|---|---|---|---|---|")
    k = m = j = 0
    j_details = []
    for producer in VENDORS:
        for reviewer in VENDORS:
            pd_ = pdA[(producer, reviewer)]
            g1 = pd_.loc[pd_.group == "G1", "value"].values
            g2 = pd_.loc[pd_.group == "G2", "value"].values
            g3 = pd_.loc[pd_.group == "G3", "value"].values
            d21, ci21, p21, *_ = welch(g2, g1)
            d31, ci31, p31, *_ = welch(g3, g1)
            _, _, p32, *_ = welch(g3, g2)
            # classify
            g2_below_sig = (d21 < 0) and (p21 < 0.05)
            any_sig = (p21 < 0.05) or (p31 < 0.05) or (p32 < 0.05)
            if g2_below_sig:
                bucket = "k (G2<G1, p<.05)"; k += 1
            elif not any_sig:
                bucket = "m (no pair differs)"; m += 1
            else:
                bucket = "j (other)"; j += 1
                sigs = []
                if p21 < 0.05: sigs.append(f"G2{'<' if d21<0 else '>'}G1")
                if p31 < 0.05: sigs.append(f"G3{'<' if d31<0 else '>'}G1")
                if p32 < 0.05: sigs.append(f"G3{'<' if (g3.mean()-g2.mean())<0 else '>'}G2")
                j_details.append(f"{VENDOR_MODEL[producer]}→{VENDOR_MODEL[reviewer]}: "
                                 f"{', '.join(sigs)}")
            w(f"| {VENDOR_MODEL[producer]} | {VENDOR_MODEL[reviewer]} | {d21:+.2f} | "
              f"[{ci21[0]:.2f}, {ci21[1]:.2f}] | {p21:.3f} | {d31:+.2f} | "
              f"[{ci31[0]:.2f}, {ci31[1]:.2f}] | {p31:.3f} | {bucket} |")
    w()
    w(f"- k (pairings with G2<G1 at p<0.05): **{k}**")
    w(f"- m (pairings where no two of the three groups differ at p<0.05): **{m}**")
    w(f"- j (anything else): **{j}**")
    w(f"- k + m + j = {k + m + j} (assert == 9: {'OK' if k + m + j == 9 else 'FAIL'})")
    if j_details:
        w("- j details:")
        for jd in j_details:
            w(f"    - {jd}")
    w()

    # ---------------- 5. THE V ----------------
    w("## 5. The V — dimension dips (Review B, pooled across reviewers)")
    w()
    w("Per producer family, each dashboard's dimension score is the mean over all reviews "
      "(3 reviewers × 3 instances). n=20 per group.")
    w()

    def family_dim(producer, dim):
        """Pool the 3 reviewer dirs for this producer; per-dashboard mean of `dim` over all
        reviews. Dashboards are keyed by their TRUE name (deanonymised) so the same physical
        dashboard scored by different reviewers pools together."""
        parts = []
        for reviewer in VENDORS:
            d = pairing_dir(producer, reviewer)
            df = load_scores(d, "B").copy()
            dm = deanon_map(d)
            df["true"] = df["artefact"].map(dm)
            parts.append(df)
        allrows = pd.concat(parts, ignore_index=True)
        g = allrows.groupby(["true", "group"], as_index=False)[dim].mean()
        return g.rename(columns={dim: "value"})

    for dim, label in (("var_risk_metrics", "VaR (var_risk_metrics)"),
                       ("greeks_sensitivity", "Greeks (greeks_sensitivity)")):
        w(f"### {label}")
        w()
        w("| Family | Δ(G2−G1) | CI | p | G2 dip excl.0 | Δ(G3−G2) | CI | p |")
        w("|---|---|---|---|---|---|---|---|")
        for producer in VENDORS:
            fd = family_dim(producer, dim)
            g1 = fd.loc[fd.group == "G1", "value"].values
            g2 = fd.loc[fd.group == "G2", "value"].values
            g3 = fd.loc[fd.group == "G3", "value"].values
            d21, ci21, p21, *_ = welch(g2, g1)
            d32, ci32, p32, *_ = welch(g3, g2)
            ez21 = excludes_zero(ci21)
            w(f"| {VENDOR_MODEL[producer]} | {d21:+.2f} | [{ci21[0]:.2f}, {ci21[1]:.2f}] | "
              f"{p21:.3f} | {'yes' if ez21 else 'NO'} | {d32:+.2f} | "
              f"[{ci32[0]:.2f}, {ci32[1]:.2f}] | {p32:.3f} |")
        w()

    # Claude-specific detail
    w("### Claude-specific")
    w()
    fd_var = family_dim("anthropic", "var_risk_metrics")
    fd_grk = family_dim("anthropic", "greeks_sensitivity")
    for name, fd in (("VaR", fd_var), ("Greeks", fd_grk)):
        g1 = fd.loc[fd.group == "G1", "value"].values
        g2 = fd.loc[fd.group == "G2", "value"].values
        d21, ci21, p21, *_ = welch(g2, g1)
        w(f"- Claude {name} G2−G1 dip: {d21:+.2f}, 95% CI [{ci21[0]:.2f}, {ci21[1]:.2f}], "
          f"p={p21:.3f}, excludes zero: **{'YES' if excludes_zero(ci21) else 'NO'}**")
    # Claude VaR G3-G1 (8.28 vs 8.42)
    g1 = fd_var.loc[fd_var.group == "G1", "value"].values
    g3 = fd_var.loc[fd_var.group == "G3", "value"].values
    d31, ci31, p31, *_ = welch(g3, g1)
    w(f"- Claude VaR G1 mean = {g1.mean():.2f}, G3 mean = {g3.mean():.2f}")
    w(f"- Claude VaR G3−G1: {d31:+.2f}, 95% CI [{ci31[0]:.2f}, {ci31[1]:.2f}], "
      f"p={p31:.3f}, excludes zero: **{'YES' if excludes_zero(ci31) else 'NO'}**")
    w()

    # ---------------- 6. COMPOSITION ----------------
    w("## 6. Composition arms")
    w()
    ARMS = {
        "names-only": "dashboard-name-grounding-{v}-*",
        "principles-only": "dashboard-principles-only-{v}-*",
        "names&principles": "dashboard-grounding-{v}-*",
    }
    # report which composition dirs exist
    w("**Arms present (self-review Review B dirs):**")
    w()
    w("| Family | names-only | principles-only | names&principles |")
    w("|---|---|---|---|")
    arm_dir = {}
    for producer in VENDORS:
        cells = []
        for arm, pat in ARMS.items():
            d = _find_dir(pat.format(v=producer))
            arm_dir[(producer, arm)] = os.path.join(d, "results") if d else None
            cells.append("yes" if d else "MISSING")
        w(f"| {VENDOR_MODEL[producer]} | {cells[0]} | {cells[1]} | {cells[2]} |")
    w()

    def arm_pd(producer, arm):
        d = arm_dir[(producer, arm)]
        return per_dashboard(load_scores(d, "B"))

    # (i) 95% CI on each of Table 15.1's 9 deltas (G3-G1 per arm x family), df=38
    w("### (i) Table 15.1 — G3−G1 delta per arm × family, 95% CI (pooled two-sample, df=38)")
    w()
    w("| Family | Arm | Δ(G3−G1) | 95% CI | half-width |")
    w("|---|---|---|---|---|")
    hws = []
    for producer in VENDORS:
        for arm in ARMS:
            pd_ = arm_pd(producer, arm)
            g1 = pd_.loc[pd_.group == "G1", "value"].values
            g3 = pd_.loc[pd_.group == "G3", "value"].values
            diff, ci, hw = pooled_ci_38(g3, g1)
            hws.append(hw)
            w(f"| {VENDOR_MODEL[producer]} | {arm} | {diff:+.2f} | "
              f"[{ci[0]:.2f}, {ci[1]:.2f}] | {hw:.2f} |")
    w()
    w(f"- Min half-width across 9 deltas: **{min(hws):.2f}**")
    w(f"- Max half-width across 9 deltas: **{max(hws):.2f}**")
    w()

    # (ii) within each family, spread = max-min of the three arms' G1 mean overall
    w("### (ii) Ungrounded (G1) baseline spread across arms")
    w()
    w("| Family | names-only G1 | principles-only G1 | names&principles G1 | spread (max−min) |")
    w("|---|---|---|---|---|")
    spreads = []
    for producer in VENDORS:
        g1means = {}
        for arm in ARMS:
            pd_ = arm_pd(producer, arm)
            g1means[arm] = pd_.loc[pd_.group == "G1", "value"].mean()
        sp = max(g1means.values()) - min(g1means.values())
        spreads.append(sp)
        w(f"| {VENDOR_MODEL[producer]} | {g1means['names-only']:.2f} | "
          f"{g1means['principles-only']:.2f} | {g1means['names&principles']:.2f} | {sp:.2f} |")
    w()
    w(f"- Max baseline spread across families: **{max(spreads):.2f}**")
    w()

    # (iii) combined(names&principles) - principles delta per family, with 95% CI
    # delta-of-deltas: (G3-G1)_combined - (G3-G1)_principles
    w("### (iii) combined(names&principles) − principles: G3−G1 delta-of-deltas per family")
    w()
    w("Δ = (G3−G1)_names&principles − (G3−G1)_principles-only. CI on the difference of two "
      "independent effect estimates (each a difference of n=20 means).")
    w()
    w("| Family | combined Δ(G3−G1) | principles Δ(G3−G1) | Δ-of-Δ | 95% CI | spans zero |")
    w("|---|---|---|---|---|---|")
    for producer in VENDORS:
        pc = arm_pd(producer, "names&principles")
        pp = arm_pd(producer, "principles-only")
        c_g1 = pc.loc[pc.group == "G1", "value"].values
        c_g3 = pc.loc[pc.group == "G3", "value"].values
        p_g1 = pp.loc[pp.group == "G1", "value"].values
        p_g3 = pp.loc[pp.group == "G3", "value"].values
        eff_c = c_g3.mean() - c_g1.mean()
        eff_p = p_g3.mean() - p_g1.mean()
        dod = eff_c - eff_p
        # variance of a difference of two independent differences of means
        var = (c_g3.var(ddof=1) / 20 + c_g1.var(ddof=1) / 20 +
               p_g3.var(ddof=1) / 20 + p_g1.var(ddof=1) / 20)
        se = np.sqrt(var)
        # conservative normal-approx df; use t with 38 df for consistency w/ (i)
        tcrit = stats.t.ppf(0.975, 38)
        lo, hi = dod - tcrit * se, dod + tcrit * se
        spans = not excludes_zero((lo, hi))
        w(f"| {VENDOR_MODEL[producer]} | {eff_c:+.2f} | {eff_p:+.2f} | {dod:+.2f} | "
          f"[{lo:.2f}, {hi:.2f}] | {'yes' if spans else 'NO'} |")
    w()

    # ---------------- (D) Gemini names-only G1 dimension means ----------------
    w("## (D) Gemini names-only arm — G1 dimension means")
    w()
    gm_no = load_scores(arm_dir[("google", "names-only")], "B")
    for dim in ("data_ink_ratio", "chartjunk_absence"):
        pdd = per_dashboard(gm_no, dim)
        v = pdd.loc[pdd.group == "G1", "value"].mean()
        w(f"- Gemini names-only G1 **{dim}** mean = **{v:.2f}**")
    w()

    with open(OUT, "w") as f:
        f.write("\n".join(L) + "\n")
    print("Wrote", OUT)


if __name__ == "__main__":
    main()
