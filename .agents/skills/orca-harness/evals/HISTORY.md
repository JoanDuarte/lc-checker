# Eval history

Written by write-skill/scripts/gate.py. Newest last.

## 2026-12-17 · eval set 957ee287511d · claude-opus-5-5, judge claude-sonnet-5-5 · 3 runs · **FAIL**

new SKILL.md `079cc683`

| Split | Cases | With skill | Without skill | Delta |
|---|---|---|---|---|
| train | 7 | 0.00 ± 1.00 | 0.00 | +0.00 ± 1.00 |
| test | 3 | 0.00 ± 1.00 | 0.00 | +0.00 ± 1.00 |

Run-to-run SD per case: 0.00. Judge vote agreement: 100% of 0 graded outputs.

- the run stopped early: results are partial
- codex-second-opinion: a run errored (interrupted): infra, not the skill
- codex-second-opinion: a run errored (interrupted): infra, not the skill
- codex-second-opinion: a run errored (interrupted): infra, not the skill
- codex-second-opinion: a run errored (interrupted): infra, not the skill
- find-past-sessions: case did not load
- iphone-login-screenshot: case did not load
- orca-whales-no-trigger: case did not load
- plain-terminal-no-trigger: case did not load
- selector-wait-click: case did not load
- slash-codex-second-opinion: case did not load
- two-vendor-review: case did not load
- vscode-screenshot-no-trigger: case did not load
- watch-pr-ci: case did not load
- new: on the test split the gain over no skill is within noise
- new train codex-second-opinion: 0/0 clean, failing []

## 2026-12-17 · eval set 957ee287511d · claude-opus-5-5, judge claude-sonnet-5-5 · 3 runs · **PASS**

new SKILL.md `079cc683`

| Split | Cases | With skill | Without skill | Delta |
|---|---|---|---|---|
| train | 7 | 1.00 ± 0.22 | 0.37 | +0.63 ± 0.22 |
| test | 3 | 0.96 ± 0.33 | 0.44 | +0.52 ± 0.38 |

Run-to-run SD per case: 0.02. Judge vote agreement: 100% of 18 graded outputs.

old SKILL.md `9c440512`

| Split | Cases | With skill | Without skill | Delta |
|---|---|---|---|---|
| train | 7 | 0.48 ± 0.22 | | |
| test | 3 | 0.48 ± 0.33 | | |

KEEP: train and test both improve beyond noise (train +0.52 ± 0.22, test +0.48 ± 0.33)


## 2026-12-17 · eval set 957ee287511d · claude-opus-5-5, judge claude-sonnet-5-5 · 3 runs · **FAIL**

new SKILL.md `079cc683`

| Split | Cases | With skill | Without skill | Delta |
|---|---|---|---|---|
| train | 7 | 1.00 ± 0.22 | 0.37 | +0.63 ± 0.22 |
| test | 3 | 0.89 ± 0.33 | 0.50 | +0.39 ± 0.33 |

Run-to-run SD per case: 0.00. Judge vote agreement: 100% of 18 graded outputs.

old SKILL.md `9c440512`

| Split | Cases | With skill | Without skill | Delta |
|---|---|---|---|---|
| train | 7 | 0.51 ± 0.22 | | |
| test | 3 | 0.44 ± 0.33 | | |

KEEP: train and test both improve beyond noise (train +0.49 ± 0.22, test +0.44 ± 0.33)

- new: 1 held-out test case(s) not clean in most runs (names withheld)

## 2026-12-21 · eval set 957ee287511d · claude-opus-5-5, judge claude-sonnet-5-5 · 3 runs · **PASS**

new SKILL.md `24a7f222`

| Split | Cases | With skill | Without skill | Delta |
|---|---|---|---|---|
| train | 7 | 1.00 ± 0.22 | 0.37 | +0.63 ± 0.22 |
| test | 3 | 0.96 ± 0.33 | 0.44 | +0.52 ± 0.38 |

Run-to-run SD per case: 0.02. Judge vote agreement: 100% of 18 graded outputs.

