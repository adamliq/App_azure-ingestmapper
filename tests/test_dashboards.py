#!/usr/bin/env python3
"""Run every dashboard query (and input-populating query) with sample tokens.

Fails if any query does not parse or raises a search error.
Requires a Splunk instance with the app installed (see tests/README.md).
"""
import glob
import html
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import splunk_rest as sr  # noqa: E402

VIEWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "App_Azure_Resource_Inventory", "default", "data", "ui", "views")


def sample_tokens():
    rows = sr.search('| inputlookup azure_entities_lookup where kind="resource" | head 1 | table _key canonical_id')
    ek = rows[0]["_key"] if rows else "0" * 64
    return {
        "ek": ek, "tok_res": ek, "tok_rg": ek, "tok_sub": ek, "tok_tenant": "unknown",
        "q_text": "kv", "q_role": "*", "q_provider": "*", "q_type": "*", "id_text": "kv",
        "predicates": "contains,extension_of", "role": "*", "state": "*", "bver": "*",
        "silent_days": "7", "lstate": "*", "sel_reason": "incomplete_tail",
        "sel_index": "azure_eh_test", "sel_sourcetype": "azinv:test:eventhub", "sel_source": "x",
        "f_id": "eh_test", "f_index": "azure_eh_test", "f_st": "*", "f_boundary": "default",
        "evt.earliest": "0", "evt.latest": "now", "act.earliest": "0", "act.latest": "now",
    }


def substitute(q, tokens):
    def rep(m):
        name, filt = m.group(1), m.group(2)
        val = tokens.get(name, "")
        if filt == "s":
            return '"' + val.replace("\\", "\\\\").replace('"', '\\"') + '"'
        return val
    return re.sub(r"\$([A-Za-z0-9_.]+)(?:\|([a-z]+))?\$", rep, q)


def main():
    sr.wait_kvstore()
    tokens = sample_tokens()
    failures = 0
    total = 0
    for path in sorted(glob.glob(os.path.join(VIEWS, "*.xml"))):
        text = open(path).read()
        for block in re.finditer(r"<search>(.*?)</search>", text, re.S):
            qm = re.search(r"<query>(.*?)</query>", block.group(1), re.S)
            if not qm:
                continue
            em = re.search(r"<earliest>(.*?)</earliest>", block.group(1))
            lm = re.search(r"<latest>(.*?)</latest>", block.group(1))
            q = substitute(html.unescape(qm.group(1)), tokens)
            earliest = substitute(em.group(1), tokens) if em else None
            latest = substitute(lm.group(1), tokens) if lm else None
            total += 1
            try:
                rows = sr.search(q, earliest, latest)
                print(f"ok   {os.path.basename(path)}: {len(rows)} rows")
            except sr.SearchError as e:
                failures += 1
                print(f"FAIL {os.path.basename(path)}: {e}\n     {q[:300]}")
    print(f"{total - failures}/{total} dashboard queries ran")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
