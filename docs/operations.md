# Operations runbook

## How collection works

* Time is split into fixed **900-second batch units**, measured by index time (`_indextime`).
  `batch_id = sha256([boundary, feed, unit_start, unit_end])`, so a unit
  always gets the same id.
* The **Planner** writes a plan for each lane (incremental, backfill, repair)
  to `azure_runs`. A **Worker** runs that plan only if the plan is still
  current, the lane is unlocked, and the search window matches the plan
  exactly.
* Every worker run writes rows under a new **generation**
  (`substr(sha256(sid),1,16)`), then *publishes* it. Publishing writes a
  manifest per batch and switches that batch's `active_generation`. Readers
  only see active generations. A run that fails part-way publishes nothing,
  and the next run overwrites its staged rows.
* Replaying a unit is idempotent: the same batch id gets a new generation and
  the counts do not change.
* The **Summary refresh** merges published observations into `azure_entities`
  and `azure_relationships`. It only processes batches that were published
  after its last mark.

## Daily checks (Health dashboard)

| Signal | Healthy | Action |
|---|---|---|
| Lane lag (incremental) | < 30 min + ingest delay | See *Worker not advancing* |
| Failed batches | 0 | See *Retry failed batches* |
| Lock | `unlocked` outside 03:12 to 03:59 | See *Stuck maintenance lock* |
| Envelope failures | low and stable | Check `TRUNCATE` with the Feed envelopes profile |
| Unresolved records | stable | Look at the reasons on the Coverage and Unresolved panels |

## Procedures

### Worker not advancing
1. Check that `collection_enabled = 1` and at least one feed is `enabled=1, validation=valid`.
2. Check that the saved-search owner is the collector account and that the account can search the feed index.
3. Look in the job inspector for skipped schedules. If the incremental lane
   regularly overruns its slot, lower `incremental_max_units`.
4. If a plan fails twice, the planner retries it one unit at a time.

### Retry failed batches
```
| `azinv_cfg_retry_failed`
```
This queues a `replace` repair that covers every failed unit. The Repair worker picks it up.

### Rebuild a time range
```
| `azinv_cfg_request_repair("1796900000", "1796986400", "replace")`
| `azinv_cfg_request_repair("1796900000", "1796986400", "shadow")`
```
* `replace` builds new generations and publishes them straight away.
* `shadow` builds generations that readers do not see. The Health dashboard
  counts the batches waiting for promotion. Compare them, then promote:
```
| `azinv_cfg_promote_shadow`
```
The previous generation is kept. To go back to it:
```
| `azinv_cfg_rollback_generation`
```

### Stuck maintenance lock
The lock blocks the planner, the workers and the summary. The *Maintenance
prune runs* search releases it at the end, and *Maintenance unlock* at 03:59
releases it as a safety net. To release it by hand, run the
**AzInv - Maintenance unlock** saved search.

### Changing the parser mapping
Edit `lookups/azinv_field_paths.csv` or `azinv_category_map.csv` in a new
app version, and raise `azinv_mapping_version`. Then run a `shadow` repair over the
retention window, compare the results, and promote.

### Retention
The prune searches keep only rows that belong to an active, shadow or
rollback generation. Rows staged in the last 24 hours are also kept.
Observations must also fall inside `observation_retention_days`. History
`state` records are always kept. Completed run records and repair requests
are removed after 30 days. Rows from superseded generations, and staged
generations that were never published, are removed. Entities are never
pruned: the all-time first and last seen times stay on the entity, and the
Lifecycle refresh tombstones entities that are no longer seen.

## Recovery from a lost KV Store
Collections are not replicated (`replicate=false`). Restore them from KV
Store backup. If no backup exists:

1. Re-import the baseline with `` `azinv_cfg_import_baseline` `` and re-add the feeds.
2. Set `backfill_days` to cover the raw index retention.
3. Enable the schedules and let the backfill rebuild the inventory.

Lifecycle history from before the earliest raw event that is still retained
cannot be recovered.
