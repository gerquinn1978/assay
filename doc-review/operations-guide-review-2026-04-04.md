# Operations Guide — Document Review

April 2026

---

## Score Summary

**Overall: 6.0 / 10**

| Criterion | Score | Notes |
|-----------|-------|-------|
| Task-oriented structure | 1.0 | Sections organised by user tasks |
| Self-contained pages | 0.5 | Recipe references README instead of being standalone |
| Microcopy quality | 0.5 | Good warning boxes, but no error message examples |
| Accuracy | 0.0 | Three factual errors against the codebase |
| Scannability | 1.0 | Strong use of headings, code blocks, tables, callouts |

---

## Critical Issues (0)

None.

---

## Important Issues (3)

### I-1: Google system prompt claim is wrong

**Location:** "System vs user prompts" section

**Claim:** "Google Gemini concatenates the system prompt before the user prompt."

**Actual:** `google.py:24-25` uses Google's native `system_instruction` parameter. No concatenation occurs. The code does this:
```python
kwargs["system_instruction"] = system_prompt
return genai.GenerativeModel(**kwargs)
```

**Fix:** Change to: "All three providers send system prompts natively — Anthropic and OpenAI as the system role, Google Gemini as `system_instruction`."

---

### I-2: Score parser header claim is wrong

**Location:** "Configuring score extraction" section

**Claim:** "Assay searches for lines matching `{field_name}: {number}` after the header."

**Actual:** `extractor.py:32-43` calls `re.search(pattern, content)` on the entire response. The `score_format.header` config field exists in the model but is never referenced by `parse_scores()`. The parser searches the entire content, not just after the header marker.

**Fix:** Change to: "Assay searches the entire response for lines matching `{field_name}: {number}`. The `header` field is reserved for future use."

Or alternatively, note that including a SCORES: header in the reviewer prompt helps the LLM format output consistently, even though the parser doesn't rely on it.

---

### I-3: Pandas glob in recipe will fail

**Location:** "Complete Experiment Recipe" section and "Group mapping (unblinding)" section

**Claim:** `pd.read_csv('grounding-experiment-*/results/scores.csv')` 

**Actual:** `pandas.read_csv()` does not support glob patterns. This would raise `FileNotFoundError`.

**Fix:** Use `glob.glob()` to resolve the path first:
```python
import glob
scores = pd.read_csv(glob.glob('grounding-experiment-*/results/scores.csv')[0])
groups = pd.read_csv(glob.glob('grounding-experiment-*/results/group-mapping.csv')[0])
```

Or use the actual directory name from the generate output.

---

## Minor Issues (3)

### M-1: No error message examples in troubleshooting

**Location:** Troubleshooting section

Troubleshooting sections describe what to do but never show what the actual error messages look like. Users troubleshoot from error messages — they see "ANTHROPIC_API_KEY environment variable not set" and search for it. Include the exact error strings so users can find the relevant section.

---

### M-2: Recipe references README instead of being self-contained

**Location:** "Complete Experiment Recipe", step 2

"Create experiment.yaml (see Quick Start in README)" breaks self-containment. A user following the recipe has to switch documents. Include a minimal config inline or repeat the essentials.

---

### M-3: Pricing table has no staleness warning

**Location:** "Estimating cost before running" section

The pricing table presents rates as current facts. Prices change. Add a note that these are the rates built into `assay/data/pricing.yaml` and may need updating. This also tells the user where to update them.

---

## Writing Quality Assessment

- **Structure (Doumont):** Strong. Every section answers "so what?" and leads with the point. The workflow → details → recipe arc is well-paced.
- **Economy (Zinsser):** Good. No filler. Code examples are appropriately sized.
- **Clarity (Orwell):** Strong. No jargon without explanation. Active voice throughout.
- **Grace (Williams):** Adequate. Some sentences could be tighter but nothing obstructs reading.

---

## Verdict

The document's structure and writing quality are strong. The three accuracy issues (I-1, I-2, I-3) are the priority — they would cause user confusion or runtime errors. Fix those, and this is a solid operations guide.
