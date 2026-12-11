# Contributing to worker-evals

Private evaluator checkout. The model-visible workspace is exactly a case's
`TASK.md` plus `starter/`; `cases.json`, checks, reference solutions, source
revisions, other trials and this repository history stay evaluator-only.

- **Cases:** Read [Cases and methodology](README.md#cases-and-methodology) and
  [Add a case or model](README.md#add-a-case-or-model) before adding/changing a
  case. Minimal synthetic data, explicit source pins and fidelity, every tested
  requirement in the task, outcome-based F2P/P2P checks. Pick the split before
  trials; calibrate holdout graders but tune only on dev.
- **Runner/model:** Read [Offline verification and manual trial](README.md#offline-verification-and-manual-trial)
  and [Run and compare models](README.md#run-and-compare-models) before changing
  the workflow, isolation or adapters. Fresh first attempts, no grader feedback
  to candidates, exact model/effort recording. No unisolated candidate execution
  or inherited credentials/tool access. Require explicit authorization for live
  provider calls; tests and calibration remain offline.
- **Done:** All cases calibrate with baseline F2P assertions failing, P2P passing,
  and references green; focused runner tests and public fake `run` smoke pass
  their expected outcome/status checks. New adapters need offline tests for
  successful, nonpassing and error outcomes. Independently review task/check
  alignment and blind inputs. Commit scoped changes locally; no remote or
  source-repo changes. Keep all artifacts private.
