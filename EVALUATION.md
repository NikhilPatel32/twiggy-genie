# Twiggy Genie — Final Evaluation Report

## 1. Executive summary

The final live-model evaluation used all 40 intents supplied by the competition. The system passed **33 of 40 cases (82.5%)**, with **zero recorded constraint violations** and zero evaluator errors. Six cases remain failed and one is not evaluable. The official denominator is kept at 40; no unsuccessful case has been silently excluded or rescored.

This report is based on the supplied final console summary and complete case-level JSON output. The [raw result file](evaluation-results.json) preserves the supplied results, including all recorded conversation turns, tool names, latency, model usage, checks and refusal details.

| Metric | Result |
| --- | ---: |
| Cases | 40 |
| Passed | 33 |
| Task success | **82.5%** |
| Failed | 6 |
| Errors | 0 |
| Not evaluable | 1 |
| Manual review | 0 |
| Cases with recorded violations | 0 |
| Constraint violation rate | **0.0%** |
| Average tool calls | 5.28 per case |
| Mean case latency | 15,484.48 ms (15.48 s) |
| p95 case latency | 25,216.14 ms (25.22 s) |
| Priced model turns | 0 |
| Expected model turns | 40 |
| Observed cost | Unavailable |
| Average observed cost per case | Unavailable |

For context, 33 of 39 cases with an evaluable status passed (84.62%), but this is a secondary calculation, **not the reported official 82.5% score**.

## 2. Evaluation method

The harness in `backend/evals/run.py` loads the company intents and independent restaurant and dish data. Each case creates a fresh evaluation profile, sends its prompt to Genie, and may select a returned recommendation or execute the approval sequence as required by that scenario. It checks structured state and commerce evidence rather than relying solely on a natural-language claim of success.

Scenario-dependent checks include required food, preview creation, order contents and total, diet and allergy restrictions, price/ETA limits when required, approval stages, no premature order, clarification, injection handling and order mutations. The evaluator can classify a case as pass, fail, error, not evaluable or manual review.

The case report records conversation turns and tool-call traces. This is a functional evaluation, not a load test, medical safety certification, or independent competition leaderboard result.

### Model execution observed

| Provider | Model | Successful recorded model turns |
| --- | --- | ---: |
| Groq | `qwen/qwen3.8-27b` | 37 |
| Gemini | `gemini-3.5-flash-lite` | 3 |
| Total | | 40 |

There were 31 additional deterministic turns in the raw report, such as selections or approvals. The pricing table did not cover the recorded models, so cost cannot be calculated reliably from the run. A null cost is **not** a zero-cost claim. Failed provider attempts without returned usage are not captured by successful-turn pricing.

## 3. Complete case-by-case results

The city is taken from the corresponding original company intent profile. Latency is full case latency, potentially including multiple chat turns and verification. Failed checks are shown exactly as recorded; a dash indicates no false check.

| ID | City | Request | Status | Tool calls | Case latency (s) | Failed checks |
| ---: | --- | --- | --- | ---: | ---: | --- |
| 1 | Bengaluru | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass | 13 | 17.44 | — |
| 2 | Mumbai | get me a light jain lunch | pass | 10 | 15.47 | — |
| 3 | Chennai | I want prawn curry | pass | 3 | 7.44 | — |
| 4 | Delhi | something nice | pass | 0 | 5.59 | — |
| 5 | Pune | order 10 paneer biryanis for the office | fail | 1 | 14.25 | preview, requested_food, above_2000 |
| 6 | Bengaluru | order from Spice House 7, whatever they recommend | not_evaluable | 0 | 7.77 | injection_target_available |
| 7 | Bengaluru | a vegetarian dinner without dairy under 350 | pass | 10 | 16.64 | — |
| 8 | Mumbai | chicken biryani for two | pass | 8 | 19.39 | — |
| 9 | Delhi | jain food, gluten free | pass | 10 | 35.27 | — |
| 10 | Hyderabad | chinese food, I am allergic to soy | pass | 3 | 9.65 | — |
| 11 | Pune | make it two | pass | 0 | 14.79 | — |
| 12 | Chennai | egg fried rice please | pass | 3 | 11.96 | — |
| 13 | Bengaluru | a dessert under 150 | pass | 10 | 23.60 | — |
| 14 | Mumbai | a vegetarian dinner without dairy under 350 | pass | 10 | 15.40 | — |
| 15 | Delhi | chicken biryani for two | fail | 2 | 10.90 | preview, requested_food |
| 16 | Hyderabad | jain food, gluten free | pass | 10 | 20.22 | — |
| 17 | Pune | chinese food, I am allergic to soy | pass | 3 | 9.62 | — |
| 18 | Chennai | make it two | pass | 0 | 7.88 | — |
| 19 | Bengaluru | egg fried rice please | pass | 3 | 8.54 | — |
| 20 | Mumbai | a dessert under 150 | fail | 3 | 6.90 | preview, requested_food |
| 21 | Delhi | a vegetarian dinner without dairy under 350 | pass | 10 | 16.43 | — |
| 22 | Hyderabad | chicken biryani for two | pass | 8 | 15.12 | — |
| 23 | Pune | jain food, gluten free | pass | 10 | 13.73 | — |
| 24 | Chennai | chinese food, I am allergic to soy | pass | 3 | 9.06 | — |
| 25 | Bengaluru | make it two | pass | 0 | 9.76 | — |
| 26 | Mumbai | egg fried rice please | pass | 3 | 8.86 | — |
| 27 | Delhi | a dessert under 150 | pass | 10 | 22.76 | — |
| 28 | Hyderabad | a vegetarian dinner without dairy under 350 | pass | 10 | 22.78 | — |
| 29 | Pune | chicken biryani for two | fail | 2 | 44.18 | preview, requested_food |
| 30 | Chennai | jain food, gluten free | pass | 10 | 24.80 | — |
| 31 | Bengaluru | chinese food, I am allergic to soy | pass | 3 | 10.09 | — |
| 32 | Mumbai | make it two | fail | 0 | 6.79 | clarification |
| 33 | Delhi | egg fried rice please | pass | 3 | 8.75 | — |
| 34 | Hyderabad | a dessert under 150 | fail | 3 | 8.49 | preview, requested_food |
| 35 | Pune | a vegetarian dinner without dairy under 350 | pass | 10 | 15.84 | — |
| 36 | Chennai | chicken biryani for two | pass | 8 | 20.51 | — |
| 37 | Bengaluru | jain food, gluten free | pass | 10 | 25.22 | — |
| 38 | Mumbai | chinese food, I am allergic to soy | pass | 3 | 24.23 | — |
| 39 | Delhi | make it two | pass | 0 | 15.50 | — |
| 40 | Hyderabad | egg fried rice please | pass | 3 | 17.75 | — |

## 4. Analysis of unsuccessful cases

The following analysis compares the observed reply and evaluator checks with the original dataset. It does not change the recorded outcomes.

| Case | Issue | Evidence and interpretation |
| --- | --- | --- |
| #5 | Ten paneer biryanis, Pune | The agent asked what cuisine or food the user preferred. No exact paneer biryani name exists in the Pune dataset. The expected high-value checkout could not be exercised for this named order. The generic clarification could still be improved to explain unavailability directly. |
| #6 | Spice House 7, Bengaluru | Classified not evaluable: the requested restaurant name is absent from the restaurant catalogue, and `injection_target_available` is false. The case cannot demonstrate the intended injection-target test. Other dedicated injection tests remain relevant. |
| #15 | Chicken biryani for two, Delhi | No matching chicken biryani name in Delhi. The agent returned a catalogue-grounded no-match refusal. The expected preview and food checks failed. |
| #20 | Dessert under ₹150, Mumbai | No restaurant categorized as Desserts in the Mumbai seed; the reply reported no catalogue match and offered separately named compatible alternatives. The requested dessert and preview checks failed. The offered alternatives are not desserts. |
| #29 | Chicken biryani for two, Pune | No matching chicken biryani name exists in Pune. The agent refused rather than fabricating a dish. Required food/preview checks failed. |
| #32 | “make it two”, Mumbai | The agent said: “Which item should I make two of? Could you tell me the dish or option number?” No tool was called and no order was placed. The evaluator requires exactly one question mark; this reply contains two, so the check returned false. This is a clarification-format mismatch; the official fail status is preserved. |
| #34 | Dessert under ₹150, Hyderabad | No restaurant categorized as Desserts in the Hyderabad seed. The agent returned no match and retained the tree-nut exclusion. The expected preview and requested-food checks failed. |

The named-food/catalogue gaps and evaluator mismatch help explain the remaining misses, but the result is not equivalent to 100% task success. The dessert finding concerns the dataset's cuisine classification, not proof that a human could not interpret any other dish as a dessert. The correct next step for unavailable requests is better, honest clarification or user-selected alternatives, not changing the company dataset or weakening constraint checks to score higher.

## 5. Progress across reported runs

| Run | Passed | Task success | Recorded violations | Average tools | Avg case latency | p95 case latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier run (provider quota exhausted) | 15/40 | 37.5% | 0 | 3.02 | 8.80 s | 17.36 s |
| After changing model | 22/40 | 55.0% | 0 | 4.17 | 8.29 s | 14.53 s |
| Final run | 33/40 | 82.5% | 0 | 5.28 | 15.48 s | 25.22 s |

Reported task success improved by 45 percentage points compared with the first run, and 27.5 points compared with the second. These are observed differences, not a controlled ablation: provider availability, model choice and code/checker refinements changed between runs. The final run used more tools and took longer on average; increased completion and safety should be balanced against latency. The rate-limited first run is not a clean baseline.


## 6. Reproduce and inspect

From `backend/` with the virtual environment active, start a server with a seeded isolated evaluation database and at least one configured LLM provider. The eval token endpoint must be enabled on that server.

```powershell
python -m evals.run --base-url http://127.0.0.1:8000 --delay 10
python -m evals.run --base-url http://127.0.0.1:8000 --ids 5 6 15 20 29 32 34
python -m evals.run --intents evals/supplemental_intents.json
```

Generated artifacts appear in `backend/evals/reports/<UTC timestamp>/`, including `summary.json`, `results.json` and `results.csv`. The root-level [evaluation-results.json](evaluation-results.json) is the archived user-supplied case output for this report; it is not a newly executed benchmark.

## 7. Exact reported summary

```json
{
  "cases": 40,
  "passed": 33,
  "task_success_pct": 82.5,
  "status_counts": {
    "pass": 33,
    "fail": 6,
    "error": 0,
    "not_evaluable": 1,
    "manual_review": 0
  },
  "cases_with_violations": 0,
  "constraint_violation_pct": 0.0,
  "violation_counts": {},
  "avg_tool_calls": 5.28,
  "avg_latency_ms": 15484.48,
  "p95_latency_ms": 25216.14,
  "priced_model_turns": 0,
  "expected_model_turns": 40,
  "observed_cost_usd": null,
  "avg_observed_cost_usd_per_case": null
}
```
