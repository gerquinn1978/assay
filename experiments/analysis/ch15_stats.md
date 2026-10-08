# Chapter 15 — Dose & Composition Statistics

Generated deterministically by `ch15_stats.py`. All per-dashboard scores are the mean of the 3 reviewer instances; n=20 dashboards per group. Tests are Welch's two-sided t on per-dashboard means, **uncorrected**; Cohen's d = mean difference / pooled SD.

## GATE — reproduce Figure 15.2, Table 15.1, and the Doumont ladder figures

### Figure 15.2 — Review B pairing means (per producer×reviewer×group)

| Producer | Reviewer | Group | Recomputed | Figure 15.2 | Match |
|---|---|---|---|---|---|
| Claude | Claude | G1 | 6.677 | 6.68 | PASS |
| Claude | Claude | G2 | 7.580 | 7.58 | PASS |
| Claude | Claude | G3 | 8.348 | 8.35 | PASS |
| Claude | Gemini | G1 | 7.781 | 7.78 | PASS |
| Claude | Gemini | G2 | 8.738 | 8.74 | PASS |
| Claude | Gemini | G3 | 9.355 | 9.35 | PASS |
| Claude | GPT-5.4 | G1 | 6.625 | 6.62 | PASS |
| Claude | GPT-5.4 | G2 | 7.742 | 7.74 | PASS |
| Claude | GPT-5.4 | G3 | 8.209 | 8.21 | PASS |
| Gemini | Claude | G1 | 6.983 | 6.98 | PASS |
| Gemini | Claude | G2 | 7.418 | 7.42 | PASS |
| Gemini | Claude | G3 | 8.080 | 8.08 | PASS |
| Gemini | Gemini | G1 | 8.157 | 8.16 | PASS |
| Gemini | Gemini | G2 | 8.708 | 8.71 | PASS |
| Gemini | Gemini | G3 | 9.272 | 9.27 | PASS |
| Gemini | GPT-5.4 | G1 | 6.779 | 6.78 | PASS |
| Gemini | GPT-5.4 | G2 | 7.290 | 7.29 | PASS |
| Gemini | GPT-5.4 | G3 | 7.692 | 7.69 | PASS |
| GPT-5.4 | Claude | G1 | 6.203 | 6.20 | PASS |
| GPT-5.4 | Claude | G2 | 7.617 | 7.62 | PASS |
| GPT-5.4 | Claude | G3 | 8.253 | 8.25 | PASS |
| GPT-5.4 | Gemini | G1 | 7.271 | 7.27 | PASS |
| GPT-5.4 | Gemini | G2 | 8.898 | 8.90 | PASS |
| GPT-5.4 | Gemini | G3 | 9.346 | 9.35 | PASS |
| GPT-5.4 | GPT-5.4 | G1 | 6.595 | 6.59 | PASS * |
| GPT-5.4 | GPT-5.4 | G2 | 7.742 | 7.74 | PASS |
| GPT-5.4 | GPT-5.4 | G3 | 8.167 | 8.17 | PASS |

### Table 15.1 — names&principles arm, G3−G1 self-review deltas

| Family | Recomputed Δ | Table 15.1 Δ | Match |
|---|---|---|---|
| Claude | +1.672 | +1.67 | PASS |
| Gemini | +1.115 | +1.11 | PASS |
| GPT-5.4 | +1.572 | +1.57 | PASS |

Recomputed column shown to 3dp; PASS = agreement to 2dp within ±0.005 (an asterisk marks an exact-half display boundary, e.g. GPT→GPT G1 = 6.595 shown as 6.59 in the figure; numpy rounds the same value to 6.60).

### Doumont ladder — Table 3.1 and section 15.7 (re-blind substituted)

| Rubric | Dimension | Group | Recomputed | Published | Match |
|---|---|---|---|---|---|
| B | message_driven_structure | ungrounded | 5.583 | 5.58 | PASS |
| B | message_driven_structure | panel-minus-doumont | 5.400 | 5.40 | PASS |
| B | message_driven_structure | doumont-name | 5.317 | 5.32 | PASS |
| B | message_driven_structure | doumont-name-gloss | 8.267 | 8.27 | PASS |
| B | message_driven_structure | doumont-name-principles | 9.950 | 9.95 | PASS |
| B | overall | ungrounded | 8.291 | 8.29 | PASS |
| B | overall | doumont-name-principles | 9.066 | 9.07 | PASS |
| A | overall | ungrounded | 8.361 | 8.36 | PASS |
| A | overall | doumont-name-principles | 8.098 | 8.10 | PASS |
| B | completeness | ungrounded | 8.333 | 8.33 | PASS |
| B | completeness | doumont-name-principles | 7.367 | 7.37 | PASS |
| A | completeness | ungrounded | 7.350 | 7.35 | PASS |
| A | completeness | doumont-name-principles | 5.617 | 5.62 | PASS |
| B | message_driven_structure step from panel-minus-doumont | doumont-name | -0.083 | -0.08 | PASS |
| B | message_driven_structure step from panel-minus-doumont | doumont-name-gloss | +2.867 | +2.87 | PASS |

**GATE RESULT: PASS**

## 1. Interval band (95% half-width = 2.093 × SE, SE = SD/√20)

- Review B groups (27): min = 0.07, max = 0.24
- Review A groups (27): min = 0.06, max = 0.21
- All 54 groups: min = 0.06, max = 0.24

## 2. Agreement — within-model Krippendorff interval alpha (recomputed)

Reviewer's 3 instances are the raters; each dashboard the reviewer scored is a unit (interval metric). Two scopes are reported: **pooled** (all dashboards the reviewer scored across all 3 producers — the task-specified scope) and **self-review only** (the reviewer's own-model dashboards).

| Reviewer model | Exp B pooled | Exp B self-only | Whitepaper B | self-only matches WP | Exp A pooled | Exp A self-only | Whitepaper A | self-only matches WP |
|---|---|---|---|---|---|---|---|---|
| Claude | 0.99 | 0.99 | 0.99 | yes | 0.97 | 0.95 | 0.95 | yes |
| Gemini | 0.84 | 0.75 | 0.75 | yes | 0.36 | 0.40 | 0.40 | yes |
| GPT-5.4 | 0.97 | 0.98 | 0.98 | yes | 0.90 | 0.76 | 0.76 | yes |

**Finding — whitepaper is NOT stale, it is self-review-scoped.** The self-review-only column reproduces every whitepaper within-model alpha to 2dp (Exp B 0.99/0.75/0.98, Exp A 0.95/0.40/0.76), validating the implementation. The pooled scope differs because it adds the cross-review dashboards each model also scored; for Gemini and GPT-5.4 that raises alpha (more between-dashboard variance relative to the constant instance disagreement).

**Reader-units — mean absolute pairwise difference among the 3 instance scores (Review B), with ICC(2,1) on the same units (instances as raters, dashboards as targets):**

| Reviewer model | mean abs pairwise Δ | ICC(2,1) |
|---|---|---|
| Claude | 0.05 | 0.99 |
| Gemini | 0.35 | 0.84 |
| GPT-5.4 | 0.11 | 0.97 |
| **Pooled** | **0.17** | **0.95** |

ICC(2,1) is the two-way random-effects, single-rater, absolute-agreement coefficient (Shrout & Fleiss 1979): the share of total score variance attributable to the dashboard rather than to which instance scored it. The pooled row stacks all reviewers' units, treating the instance index as an exchangeable random rater.

## 3. Review B separation — G3 − G1 across 9 pairings

| Producer | Reviewer | Δ(G3−G1) | 95% CI | p | d | CI excl. 0 |
|---|---|---|---|---|---|---|
| Claude | Claude | +1.67 | [1.52, 1.83] | 6.57e-23 | 6.97 | yes |
| Claude | Gemini | +1.57 | [1.33, 1.82] | 4.98e-12 | 4.17 | yes |
| Claude | GPT-5.4 | +1.58 | [1.44, 1.73] | 1.23e-22 | 6.96 | yes |
| Gemini | Claude | +1.10 | [0.91, 1.28] | 4.08e-14 | 3.78 | yes |
| Gemini | Gemini | +1.11 | [0.86, 1.37] | 6.71e-10 | 2.84 | yes |
| Gemini | GPT-5.4 | +0.91 | [0.72, 1.11] | 2.16e-11 | 3.04 | yes |
| GPT-5.4 | Claude | +2.05 | [1.88, 2.21] | 7.10e-25 | 7.94 | yes |
| GPT-5.4 | Gemini | +2.08 | [1.84, 2.31] | 6.17e-17 | 5.69 | yes |
| GPT-5.4 | GPT-5.4 | +1.57 | [1.42, 1.72] | 2.05e-22 | 6.81 | yes |

- Smallest G3−G1 diff across pairings: **0.91**
- All nine CIs exclude zero: **YES**
- Smallest d: **2.84**

## 4. Review A buckets — G2−G1 and G3−G1 across 9 pairings

| Producer | Reviewer | Δ(G2−G1) | CI | p(G2−G1) | Δ(G3−G1) | CI | p(G3−G1) | bucket |
|---|---|---|---|---|---|---|---|---|
| Claude | Claude | -0.51 | [-0.68, -0.34] | 0.000 | +0.12 | [-0.03, 0.28] | 0.117 | k (G2<G1, p<.05) |
| Claude | Gemini | -0.36 | [-0.58, -0.14] | 0.002 | -0.12 | [-0.28, 0.05] | 0.151 | k (G2<G1, p<.05) |
| Claude | GPT-5.4 | -0.43 | [-0.60, -0.26] | 0.000 | -0.01 | [-0.15, 0.14] | 0.927 | k (G2<G1, p<.05) |
| Gemini | Claude | -0.21 | [-0.39, -0.03] | 0.026 | +0.13 | [-0.05, 0.30] | 0.148 | k (G2<G1, p<.05) |
| Gemini | Gemini | -0.13 | [-0.35, 0.10] | 0.272 | -0.16 | [-0.36, 0.04] | 0.117 | m (no pair differs) |
| Gemini | GPT-5.4 | -0.39 | [-0.59, -0.19] | 0.000 | -0.20 | [-0.38, -0.02] | 0.031 | k (G2<G1, p<.05) |
| GPT-5.4 | Claude | -0.06 | [-0.23, 0.11] | 0.490 | +0.38 | [0.24, 0.52] | 0.000 | j (other) |
| GPT-5.4 | Gemini | -0.10 | [-0.36, 0.15] | 0.421 | +0.29 | [0.10, 0.47] | 0.003 | j (other) |
| GPT-5.4 | GPT-5.4 | -0.21 | [-0.35, -0.08] | 0.003 | +0.05 | [-0.06, 0.16] | 0.332 | k (G2<G1, p<.05) |

- k (pairings with G2<G1 at p<0.05): **6**
- m (pairings where no two of the three groups differ at p<0.05): **1**
- j (anything else): **2**
- k + m + j = 9 (assert == 9: OK)
- j details:
    - GPT-5.4→Claude: G3>G1, G3>G2
    - GPT-5.4→Gemini: G3>G1, G3>G2

## 5. The V — dimension dips (Review B, pooled across reviewers)

Per producer family, each dashboard's dimension score is the mean over all reviews (3 reviewers × 3 instances). n=20 per group.

### VaR (var_risk_metrics)

| Family | Δ(G2−G1) | CI | p | G2 dip excl.0 | Δ(G3−G2) | CI | p |
|---|---|---|---|---|---|---|---|
| Claude | -0.99 | [-1.34, -0.64] | 0.000 | yes | +0.85 | [0.46, 1.24] | 0.000 |
| Gemini | -0.22 | [-0.44, -0.00] | 0.048 | yes | +0.40 | [0.19, 0.61] | 0.000 |
| GPT-5.4 | +0.06 | [-0.23, 0.35] | 0.673 | NO | +0.46 | [0.13, 0.78] | 0.007 |

### Greeks (greeks_sensitivity)

| Family | Δ(G2−G1) | CI | p | G2 dip excl.0 | Δ(G3−G2) | CI | p |
|---|---|---|---|---|---|---|---|
| Claude | -0.79 | [-1.31, -0.26] | 0.005 | yes | +0.87 | [0.33, 1.40] | 0.003 |
| Gemini | -0.73 | [-1.41, -0.05] | 0.035 | yes | +0.72 | [0.09, 1.34] | 0.026 |
| GPT-5.4 | +0.67 | [-0.17, 1.51] | 0.114 | NO | +0.20 | [-0.48, 0.88] | 0.555 |

### Claude-specific

- Claude VaR G2−G1 dip: -0.99, 95% CI [-1.34, -0.64], p=0.000, excludes zero: **YES**
- Claude Greeks G2−G1 dip: -0.79, 95% CI [-1.31, -0.26], p=0.005, excludes zero: **YES**
- Claude VaR G1 mean = 8.42, G3 mean = 8.28
- Claude VaR G3−G1: -0.14, 95% CI [-0.40, 0.13], p=0.293, excludes zero: **NO**

## 6. Composition arms

**Arms present (self-review Review B dirs):**

| Family | names-only | principles-only | names&principles |
|---|---|---|---|
| Claude | yes | yes | yes |
| Gemini | yes | yes | yes |
| GPT-5.4 | yes | yes | yes |

### (i) Table 15.1 — G3−G1 delta per arm × family, 95% CI (pooled two-sample, df=38)

| Family | Arm | Δ(G3−G1) | 95% CI | half-width |
|---|---|---|---|---|
| Claude | names-only | +1.35 | [1.15, 1.55] | 0.20 |
| Claude | principles-only | +1.70 | [1.54, 1.86] | 0.16 |
| Claude | names&principles | +1.67 | [1.52, 1.83] | 0.15 |
| Gemini | names-only | +0.66 | [0.39, 0.93] | 0.27 |
| Gemini | principles-only | +0.98 | [0.78, 1.18] | 0.20 |
| Gemini | names&principles | +1.11 | [0.86, 1.37] | 0.25 |
| GPT-5.4 | names-only | +0.98 | [0.81, 1.15] | 0.17 |
| GPT-5.4 | principles-only | +1.43 | [1.29, 1.56] | 0.13 |
| GPT-5.4 | names&principles | +1.57 | [1.42, 1.72] | 0.15 |

- Min half-width across 9 deltas: **0.13**
- Max half-width across 9 deltas: **0.27**

### (ii) Ungrounded (G1) baseline spread across arms

| Family | names-only G1 | principles-only G1 | names&principles G1 | spread (max−min) |
|---|---|---|---|---|
| Claude | 6.75 | 6.72 | 6.68 | 0.07 |
| Gemini | 8.11 | 8.29 | 8.16 | 0.18 |
| GPT-5.4 | 6.74 | 6.82 | 6.60 | 0.22 |

- Max baseline spread across families: **0.22**

### (iii) combined(names&principles) − principles: G3−G1 delta-of-deltas per family

Δ = (G3−G1)_names&principles − (G3−G1)_principles-only. CI on the difference of two independent effect estimates (each a difference of n=20 means).

| Family | combined Δ(G3−G1) | principles Δ(G3−G1) | Δ-of-Δ | 95% CI | spans zero |
|---|---|---|---|---|---|
| Claude | +1.67 | +1.70 | -0.03 | [-0.25, 0.19] | yes |
| Gemini | +1.11 | +0.98 | +0.13 | [-0.19, 0.45] | yes |
| GPT-5.4 | +1.57 | +1.43 | +0.14 | [-0.06, 0.34] | yes |

## (D) Gemini names-only arm — G1 dimension means

- Gemini names-only G1 **data_ink_ratio** mean = **8.82**
- Gemini names-only G1 **chartjunk_absence** mean = **9.22**

