# Security, permissions and Cloud / Defender notes

## Permissions matrix

| Object | reader | operator | admin | collector |
|---|---|---|---|---|
| Dashboards: Overview, Explorer, Resource detail, Relationships, Types and ingestion, Coverage, Lifecycle | read | read | read | read |
| Dashboard: Health | - | read | read | - |
| Dashboard: Configuration | - | - | read | - |
| Collections: entities, relationships, observations, history, coverage, unresolved | read | read | read + write | read + write |
| Collection: `azure_runs` (plans, repair requests) | read | read + write | read + write | read + write |
| Collections: `azure_config`, `azure_baseline` | read | read | read + write | read |
| Macros | read | read | read | read |
| Saved searches | - | read | read | read |
| Raw Azure indexes | not needed | not needed | as granted | **required** (set `srchIndexesAllowed`) |

`admin` and `sc_admin` have full access. The app's objects are not
exported (`export = none`). Users without one of the app roles cannot read
the collections through the UI, `inputlookup` or the KV Store REST API.
`tests/test_access.py` checks this.

**Grant `azinv_reader` only to users who may see the summary of every feed
index.** The collections hold resource IDs, names, types, caller identities and
tenant relationships derived from those indexes.

## Input handling

* **No arbitrary SPL.** Every configuration change goes through a macro with
  a `validation` expression. Feed index and sourcetype must match
  allowlist patterns. Settings are a fixed list of names with numeric values.
  Keys are 64-character hex, and GUIDs are lower-case GUIDs.
* Feed values are **checked again** each time they are read (`azinv_feeds`), so a
  KV document edited by hand cannot inject search terms. Index and
  sourcetype are emitted as quoted `index="..."` and `sourcetype="..."` terms.
* Dashboard tokens are passed with the `|s` (quoted) filter. Links use
  `|u` encoding. No dashboard uses `<html>` panels with tokens, custom
  JavaScript or the `map` command.
* Table output that may be exported runs through `azinv_csv_safe`, which
  prefixes `= + - @` and tab/CR values with `'` so spreadsheets do not
  treat them as formulas.
* **No raw payloads are stored.** Only parsed identifiers, types, names,
  times, hashes (schema and ARM-ID fingerprints) and counts reach KV Store.
  An envelope that is invalid JSON and exactly `azinv_index_truncate_bytes`
  long is reported as `truncated` and never parsed.

## Splunk Cloud (Victoria) compatibility

* No `bin/`, `appserver/`, scripted or modular inputs, custom commands,
  Python, JavaScript, binaries, `.conf` files outside the Cloud allowlist, or
  outbound connections.
* KV Store only. No `local/` directory and no lookups written to disk at run time.
* AppInspect 4.4.1, `--mode precert`, run with the `cloud` tags, the
  `private_victoria` tags and with all tags: **0 failures, 0 errors**. The reports
  are in `docs/appinspect/`. Remaining items:
  * `check_for_updates_disabled` (warning). The handover spec says **not** to set
    `check_for_updates = false`, so this warning stays on purpose. If
    your Cloud admin team prefers no warnings for a private app, add
    `check_for_updates = false` to `[package]` in `app.conf`.
  * `check_collections_conf` (informational, "No action required").
  * `check_for_valid_package_id` is skipped: there is no `app.manifest`, which is optional.
  * `check_for_sched_saved_searches_earliest_time` is skipped for the
    `[default]` stanza. Every saved search sets its own dispatch window.

## Microsoft Defender / EDR heuristics

The package was built and checked to avoid the patterns that commonly cause
AV/EDR false positives on Splunk apps:

* Only `.conf`, `.meta`, `.xml`, `.csv` and `.md` files. No executable bit on any
  file (`0644` files, `0755` directories). Owner uid/gid is 0, timestamps are
  fixed, and the tar.gz is deterministic (`tools/build_spl.py`).
* No scripts of any kind, no PowerShell, no `cmd`, no base64 blobs, no
  encoded commands, no URLs or download strings, no `eval(` tokens (the
  SPL `eval` command is used only in its command form), and no LOLBin names.
* No obfuscation. The fixtures are readable synthetic JSON with
  documentation-range GUIDs.
