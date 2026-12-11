# Avoid duplicate scan planning

In our market-data reader, a scan's expensive file planning currently happens
once during admission and then again during reading. Avoid this duplicate work.

For both `query` and `retained_counts`, plan exactly once per invocation and
consume the **exact admitted tasks from that scan**, not a second plan or a
cache from a different call. The planner can return a single-pass iterator.
Preserve snapshot selection, row filtering, ordered projection, batch results,
retained fragment counts (inclusive lower/exclusive upper), empty results and
reader cleanup. Independent calls must use their own scan-local plan.

Before reading any payload, admit **all** planned tasks: paths must remain
under the synthetic root, sizes must match, delete tasks are unsupported, and
sealed partitions are forbidden. Reject with `ValueError` before any `read`
event even when only the last planned task is invalid. Do not remove the
admission checks.

The local standard-library fixture models a scan and reader API using synthetic
metadata and rows. `Table.events` records plans, reads and reader closure. Keep
`query`, `retained_counts`, `Table` and `FileTask` interfaces. No real market
feeds, external storage or Iceberg installation are required.
