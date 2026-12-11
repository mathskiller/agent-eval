# Discover proposal structure through the round CLI

A researcher using only our public round CLI can discover the operation names
but can't discover the required proposal keys or constraints. Make it possible
to construct a valid proposal and call `check` without reading the source or
knowing the field names in advance.

* `python3 round_cli.py modules` (JSON on stdin, empty object by default) must
  include a `proposal_schema` in the returned `value`. Use the public object
  descriptor format: `type: "object"`, `required` (all required keys),
  `properties` (each key describing `type: "string", nonblank: true`),
  `additionalProperties: false`, and `max_encoded_bytes` (the actual canonical
  encoded proposal byte cap, including trailing newline). The descriptor must
  match `check`'s existing representation contract, not broaden it.
* The `brief` guidance must direct researchers to `modules` and explicitly
  mention `proposal_schema` for the required proposal keys and constraints.
* Preserve the current operations and argument names, JSON reply conventions,
  no-execution check and rejection of invalid proposals or candidate syntax.
  A valid check returns the SHA-256 identities of the exact candidate source
  bytes and canonical proposal bytes. Discovery and check must not execute the
  candidate or write state.

This standard-library fixture models a local CLI and representation validator,
not the authenticated broker or an actual research evaluator. No network or
research jobs are needed.
