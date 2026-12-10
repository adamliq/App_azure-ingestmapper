#!/usr/bin/env python3
"""Access-control test: a user without an app role cannot read the inventory.

Creates two local users on a disposable test instance (AZINV_E2E_CONFIRM=yes):
  azinv_t_none   - role user only
  azinv_t_reader - roles user + azinv_reader
"""
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import splunk_rest as sr  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def ensure_user(name, roles, pw):
    body = urllib.parse.urlencode([("roles", r) for r in roles] + [("password", pw)]).encode()
    for path, extra in ((f"/services/authentication/users/{name}", b""),
                        ("/services/authentication/users", b"name=" + name.encode() + b"&")):
        req = urllib.request.Request(sr.URL + path + "?output_mode=json", data=extra + body)
        req.add_header("Authorization", sr._auth())
        try:
            urllib.request.urlopen(req, context=sr._ctx).read()
            return
        except urllib.error.HTTPError:
            continue
    raise RuntimeError(f"could not create user {name}")


def can_read(creds, query):
    try:
        rows = sr.search(query, creds=creds)
        return len(rows) > 0 and rows[0].get("count", "0") != "0"
    except sr.SearchError:
        return False


def rest_kv(creds, collection):
    try:
        out = sr.request(f"/servicesNS/nobody/{sr.APP}/storage/collections/data/{collection}?output_mode=json&limit=1", None, creds)
        return len(out) > 0 if isinstance(out, list) else False
    except urllib.error.HTTPError:
        return False


def main():
    if os.environ.get("AZINV_E2E_CONFIRM") != "yes":
        sys.exit("Set AZINV_E2E_CONFIRM=yes to confirm this is a disposable test instance.")
    sr.wait_kvstore()
    pw = "T" + secrets.token_hex(12) + "!"
    ensure_user("azinv_t_none", ["user"], pw)
    ensure_user("azinv_t_reader", ["user", "azinv_reader"], pw)
    none, reader = ("azinv_t_none", pw), ("azinv_t_reader", pw)
    for coll in ("azure_entities", "azure_observations", "azure_relationships", "azure_coverage", "azure_config"):
        q = f"| inputlookup {coll}_lookup | stats count"
        check(f"no-role user cannot read {coll} via inputlookup", not can_read(none, q))
        check(f"no-role user cannot read {coll} via REST", not rest_kv(none, coll))
        check(f"reader can read {coll}", can_read(reader, q))
    check("reader cannot write configuration",
          not can_read(reader, '| makeresults | eval _key="settings", config_type="settings", collection_enabled=0 | outputlookup append=true key_field=_key azure_config_lookup | stats count')
          or sr.search('| inputlookup azure_config_lookup where _key="settings" | table collection_enabled')[0].get("collection_enabled") != "0")
    check("reader cannot write entities",
          not can_read(reader, '| makeresults | eval _key="x", kind="resource" | outputlookup append=true key_field=_key azure_entities_lookup | stats count')
          or not sr.search('| inputlookup azure_entities_lookup where _key="x" | stats count')[0].get("count") != "0")
    sr.search('| inputlookup azure_entities_lookup | where _key!="x" | outputlookup override_if_empty=false azure_entities_lookup')
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} checks passed")
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
