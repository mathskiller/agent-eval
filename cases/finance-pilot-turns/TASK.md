# Bounded operator pilot

The campaign driver currently runs until completion, stall, or its normal
ceiling. Add an optional `--pilot-turns N` to `pilot.py` so an operator can
inspect a small number of turns and later continue the same durable campaign.

* N must be a positive integer (invalid caps are argument errors, exit 2).
  It caps launches in **this invocation**, not candidate budget or journal
  length. Count paid iterations, free measurements, final-assessor and
  report-only launches. Keep the existing `--max-iterations` ceiling and its
  remaining-budget-plus-one argument guard for unstopped campaigns.
* When a successful launch reaches the pilot cap and work remains, print the
  JSON event `{"status":"paused","reason":"pilot_turn_limit","turns":N,
  "stopped":<current journal stop flag>}` and exit 0. Completed campaigns
  with a report return success without a pause or any extra launch. A stall
  without progression stays a failure, not a pause.
* Resume using the same state, notes and turn script. Iteration launch/log
  labels use the **pre-launch journal experiment count** (`iter-XX`, at least
  two digits), not the invocation loop number. A recorded early stop must
  never launch another proposal turn; only a missing report may be written.
* In pilot mode, any nonzero simulated agent exit stops immediately with
  exit 1 and JSON `{"status":"inspection_required","reason":"agent_failed"}`,
  even if the journal advanced or a report was written. Never retry the failed
  launch or roll back its durable state. Preserve ordinary non-pilot behavior
  apart from the durable iteration labels.

The local fixture consumes a JSON list of `[action, exit_code]` pairs and
persists `experiments`, `remaining` and `stopped` in a state file. Its fake
agent records one iteration/measurement/early stop/final/report per launch;
existing `agent` and `campaign` simulate the journal and logs. Keep the CLI and
these behaviors. Standard library only; do not launch a real worker.
