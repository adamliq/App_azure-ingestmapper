# Known limitations

* **Observed inventory only.** A resource that never appears in an indexed
  event is not in the inventory. Coverage shows `never_observed` or
  `unknown` for that area. It never claims the resource does not exist. Resources that only
  emit metrics, or whose diagnostic settings are off, may be missing.
* **No graph visualisation.** The Relationships dashboard is tabular. Simple
  XML has no Cloud-vetted graph visualisation that needs no custom
  JavaScript, and custom JavaScript is excluded on purpose.
* **SPL concurrency.** Splunk has no transactions. The lane checks
  (plan freshness, lock, window match) and per-batch generations make
  concurrent or replayed runs safe, but two runs can still race in the short
  gap between a lane check and a KV write. If they do, at worst one of them
  publishes a duplicate generation of the same unit, which the next run
  replaces. Do not run the worker searches by hand while their schedules are enabled.
* **KV Store scale.** The design targets up to roughly a few million
  observation rows within the retention window. For larger estates,
  lower `observation_retention_days` or raise the unit counts. Expect
  `outputlookup` rewrites in the summary and the prune searches to take
  minutes. A summary-index option is not part of 1.0.0.
* **Time.** Batching uses `_indextime`. Each worker also bounds the search
  by the Splunk `_time` window `[unit_start - late_tolerance_seconds,
  unit_end + future_tolerance_seconds]` so that it can use the time-bucketed
  index. An event whose `_time` is earlier than `late_tolerance_seconds`
  before it was indexed, or later than `future_tolerance_seconds` after, is
  **not processed**. Keep the defaults (7 days and 1 day) unless your
  sourcetype's timestamp extraction is unreliable. Record times later than
  index time are capped for evidence and coverage.
* **Ownership inference.** An ownership edge is written only for direct ARM
  containment, or for an explicit tenant or subscription field. When the
  candidate owners conflict, the case goes to `azure_unresolved` rather than
  being guessed. Guest and cross-tenant sign-ins create
  `home_tenant_of_signin` and `resource_tenant_of_signin` edges, not ownership.
* **AppInspect warning:** `check_for_updates_disabled` stays, because the spec says so
  (see [security.md](security.md)).
* **Not yet tested:** real production feeds at peak volume, Splunk Cloud
  itself (tested on Splunk Enterprise 9.4.3), search head clustering,
  batch boundaries at the exact `_indextime` second, and feeds from add-ons whose
  envelope shape differs from the `records[]` Event Hub format.
