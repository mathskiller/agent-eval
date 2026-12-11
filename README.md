# agent-eval: private coding-worker evals

Small, deterministic local adaptations of historical bugs, for controlled
comparisons of model/effort pairs. Not a production benchmark or a leaderboard.
The **Pi adapter measures tool-less patch generation**, not the full production
coding worker with shell, tools, and iterative test feedback.

## Cases and methodology

| Split | Case | Fidelity |
|---|---|---|
| dev | `finance-audit-task` | Historical render function excerpt, synthetic support files |
| dev | `prediction-proposal-discovery` | Synthetic CLI and historical proposal contract |
| dev | `finance-pilot-turns` | Synthetic durable loop with scripted launches |
| holdout | `prediction-scan-planning` | Synthetic in-memory scan/batch reader |

`python3 -B eval.py list` gives exact source revisions, task families, fidelity
limits and check names. Real broker, portfolio, Iceberg and Pi-launch integration
are deliberately absent; the optional weekly-funding case is not included.

Following [SWE-bench Verified](https://openai.com/index/introducing-swe-bench-verified/)
and [Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents),
each case has a public task and pinned starter, protected outcome checks and a
known-correct reference. Calibration requires every fail-to-pass (F2P) check to
fail by assertion on the original, every pass-to-pass (P2P) check to pass there,
and **all** checks to pass on the reference. A reference is one solution, not a
required patch. Audit prose checks use the vocabulary contract in its brief;
they are not a general semantic judge. Review the small graders as well as the
scores. These are adapted tasks, not replays of the full historical repositories.

Tune the harness, tools, time budgets and model choices on **dev only**. Freeze
and commit that configuration before comparing on holdout. Calibration on
holdout is a grader correctness check, not model tuning. Do not show models
checks, references, results, source revisions or previous trials. Keep this
checkout, work products and records private. The existing origin is retained;
do not fetch/push network remotes or publish this suite.

## Offline verification and manual trial

Requirements: Linux with working bubblewrap (`bwrap`), a merged `/usr` layout
and `/usr/bin/python3` (stdlib only). Tested with bubblewrap 0.11.1, Python
3.14.4. No dependency installs or network are needed for these commands:

```bash
cd /home/shan/workplace/agent-eval
python3 -B eval.py probe
python3 -B eval.py calibrate
python3 -B -m unittest discover -s tests -v
```

Calibration drives the same public prepare/grade commands as a trial. For a
manual trial, pick a case and a fresh directory:

```bash
work=$(mktemp -d)
python3 -B eval.py prepare finance-audit-task "$work/trial"
# Trusted demonstration only: solve with the known reference (not a model trial).
cp cases/finance-audit-task/reference/automation.py "$work/trial/automation.py"
python3 -B eval.py grade finance-audit-task "$work/trial"
```

For a real manual worker, instead transfer **only** `trial/` into a disposable
isolated/offline runner with no host or evaluator mounts, credentials or ambient
agent configuration. Give the worker `TASK.md` and the starter files; let it
edit there. Stop the worker, transfer the ordinary file-only workspace back to
an offline disposable evaluator with the suite checkout, and run `grade` as
above. Remove `.git` and `__pycache__` before transfer; use `python3 -B` for local
experiments. `prepare` rejects existing destinations. `grade` copies a bounded
regular-file tree into a temporary directory, then runs evaluator-owned checks
in independent offline bubblewrap processes with read-only workspace/check
mounts, empty environment except minimal runtime variables, per-check wall
limit (8 seconds), and output/memory bounds. It never falls back to host Python
for candidate code. Exit 0 = all passed, 1 = failed assertion or attributable
candidate exception, 2 = invalid input or check/harness error. `probe` fails closed if isolation is unavailable.

A folder is not an isolation boundary. Use a clean disposable Linux VM or
container host for untrusted submissions; do not supply an arbitrary filesystem
tree from a running worker on a credentialed host. Bubblewrap shares a kernel
and system `/usr`; the pilot is not a comprehensive hostile-code or resource
isolation system. Graders can be inspected by candidate code **during grading**
(in the sandbox); hidden means unavailable during solving, not tamper-proof test
execution. This suite targets cooperative coding models, not malicious scorers.

## Run and compare models

First exercise the complete runner offline. The fake adapter is an evaluator
fixture selecting a reference, no-op or scripted error; it is not a model score.

```bash
runs=$(mktemp -d)
rc=0
python3 -B eval.py run --case finance-audit-task --adapter fake \
  --model fixture/model --thinking high --repetitions 3 \
  --fake-outcomes reference,noop,error --output "$runs/smoke" || rc=$?
test "$rc" -eq 2  # expected: passed, failed, adapter_error; pass@1 = 1/3
```

`run` accepts repeated `--case`, `--split dev|holdout`, or neither (all cases).
Each case × repetition starts from a new prepared workspace and receives one
adapter attempt, with no retry or repair using grader feedback. The model sees
only the task plus starter source text. The Pi response is a JSON map of full
replacement contents for existing starter files. No new files/deletions,
arbitrary shell patches, model tools or executable response interpretation.

**Online boundary:** only `--adapter pi --allow-online` calls a live provider.
That command may consume paid tokens. Use a disposable evaluator with the
trusted installed Pi release, Node, and a **separate private (0700) trusted agent
config/auth directory** containing only the operator-approved provider setup.
The dedicated directory must not overlap the resolved ambient `~/.pi/agent`
(itself, an ancestor, or a descendant). Do not mount router, source repos,
prior sessions or extensions. Configure the directory outside this suite as
an isolated Pi client; use narrow disposable credentials. For API-key auth,
`--pi-env OPENAI_API_KEY` (or the appropriate explicitly exported `*_API_KEY`,
`*_AUTH_TOKEN`, `*_OAUTH_TOKEN`) forwards only that named variable to the Pi
client. No credential is copied into the trial or passed to its grader. The
online Pi process is trusted, network-enabled (shared network namespace), and
may update the dedicated client configuration/auth; **do not use an existing
production agent dir**. All returned code is graded offline in a separate
sandbox. Use an approved remote provider for these sanitized fixtures only.

Pi 1.9.1's installed help and `docs/json.md`, `docs/message-types.md` document
`--mode json`, `--agent-dir`, `--no-tools`, `--no-session`, `--no-extensions`,
`--no-mcp`, `--no-context-files`, `--no-skills`, `--no-prompt-templates`,
`--no-themes`, `--no-approve`, `--offline`, `--provider`, `--model`, `--thinking`.
`--offline` on Pi disables startup network operations, **not** the requested
completion. The adapter disables resources/tools, reads one completed assistant
message and requires the actual reported provider/model and thinking level to
match exactly. Missing/mismatched identity, abnormal completion, or multiple
assistant attempts are adapter errors. Extension-defined virtual/router models
are intentionally unsupported; use exact physical provider/model IDs.

Nonzero Pi exits record the process status and a fixed reported diagnostic
category only (`unknown_provider`, `missing_client_api_key`,
`sandbox_startup_error`, or `unclassified`); raw client output is not retained.
These categories are not evidence of model quality or provider/account failure.
For operator-only setup diagnosis, in the network-disabled isolated client
with the same dedicated state and explicitly selected credentials, use Pi's
`--offline --list-models <model-id>` instead of sending a prompt. Check for
an exact provider/model row, not a fuzzy match. If unavailable, stop and
resolve the dedicated client setup before authorizing a separate new run;
never retry a recorded first attempt. A listed model does not establish live
provider readiness.

The installed-client error regression can be run with
`AGENT_EVAL_TEST_PI_RELEASE="$PI_RELEASE" python3 -B -m unittest discover -s tests -v`.
It uses empty temporary agent state, no credentials and a disabled network.

Example Bash sequence (enter the exact Sol and Terra provider/IDs supported by
your dedicated Pi client; no code changes or router settings needed):

```bash
PI_RELEASE="$HOME/.pi/agent/install/releases/$(cat "$HOME/.pi/agent/install/current-version")"
read -r -p 'Dedicated Pi agent directory: ' PI_AGENT_DIR
read -r -p 'Exact provider/Sol model ID: ' SOL_MODEL
read -r -p 'Exact provider/Terra model ID: ' TERRA_MODEL
runs=$(mktemp -d)
common=(--adapter pi --allow-online --pi-release "$PI_RELEASE" \
  --pi-agent-dir "$PI_AGENT_DIR" --split dev --repetitions 3 --timeout 180)
# If the client needs an exported API key, append e.g. --pi-env OPENAI_API_KEY to common.
python3 -B eval.py run "${common[@]}" --model "$SOL_MODEL" --thinking high --output "$runs/sol-high"
python3 -B eval.py run "${common[@]}" --model "$SOL_MODEL" --thinking xhigh --output "$runs/sol-xhigh"
python3 -B eval.py run "${common[@]}" --model "$TERRA_MODEL" --thinking high --output "$runs/terra-high"
```

Use the same committed suite, cases, repetitions, timeout and adapter settings
for each pair. Pi uses the selected provider's output/reasoning budget; there
is no common token cap across providers. Changing thinking effort is the
experimental treatment, not a retry. Once decisions are frozen, run the same
commands with `--split holdout` and new output paths. Actual paid trials have
not been run in the pilot; verify a single authorized trial and dispatch
identity before committing a larger budget. Changing model ID is a CLI option.

Each `<output>/<case>/<trial>/record.json` includes requested model and effort,
reported identity and token counts if available, suite revision/dirty flag,
input and submission identities, first-attempt status, adapter/grade/total
elapsed seconds and check outcomes. The workspace is retained privately for
review. The output directory must be new. `summary.json` and CLI stdout report
`pass_at_1 = passed / attempted` across **all** first attempts, not the best of
k. Report the case counts and outcome categories alongside the rate: `passed`,
`failed` (assertion or attributable candidate exception), `invalid_patch`
(model response unusable), `adapter_error`, `timeout`, `grader_error` (check
couldn't produce a valid result; inspect ambiguous exceptions before attributing
to the harness). Errors are not silently discarded or counted as successes. Exit 0
means all pass, 1 means nonpass without process errors, 2 means at least one
process error or setup failure. Partial runs retain completed records; do not
silently replace a failed first attempt. Fake scores are excluded from model
comparisons. Small sample sizes and simplified fixtures limit conclusions.

## Add a case or model

1. Select a historical change with a bounded observable behavior; choose dev or
   holdout before model runs. Read only the necessary source/test revisions.
   Write source IDs, task family, and exact fidelity/omissions in `cases.json`.
   Reject any fixture requiring private data or external jobs.
2. For `cases/<new-id>/`, add `TASK.md` (a sanitized problem statement with all
   tested contracts, no fix or hidden check hints) and `starter/` (minimal
   broken standard-library Python source). Example: `finance-audit-task` uses
   an extracted render function; `prediction-scan-planning` models the public
   query behavior without a database. The starter must contain only public
   UTF-8 source files; no repo history, test answers, or evaluator code.
3. Add protected `checks.py`: named no-argument functions that assert outcomes
   through the relevant interface. Put names in `fail_to_pass` and
   `pass_to_pass` arrays in `cases.json`. Use synthetic varying inputs and
   assert results, failure boundaries, and regressions, not the reference's
   internal algorithm. An unexpected exception is an error, not F2P failure.
   Add `reference/` with the complete known-correct replacement source files
   at the same relative paths. They must be expressible by the adapter's
   existing-file edit protocol; otherwise explicitly revise and test the
   protocol before adding such a case.
4. Run `python3 -B eval.py calibrate`; require red F2P, green P2P on **every**
   baseline and green references. Run `python3 -B -m unittest discover -s tests -v`
   and the offline fake smoke. Independently review prompt/check alignment,
   alternative solutions, data minimization and public/private separation.
   Commit the reviewed pin locally. Do not tune after seeing holdout scores.
5. To compare another model, supply its exact provider/ID and effort to the Pi
   command. For a new adapter, keep the input restricted to public prepared
   files, bound the attempt, validate structured edits, record actual identity
   and distinguish response, transport and grade failures. Add an offline
   deterministic end-to-end test before enabling the online boundary. No paid
   model call is required to validate a new fixture or runner change.
