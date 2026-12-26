#!/usr/bin/env python3
"""Change one field of published Zenodo records, and prove that nothing else changed.

``zenodo/edits/plan.json`` lists the records. Each entry has an ``id`` and either

* ``description``: ``[[old, new], ...]``, pairs of exact text; every ``old`` must stand once in the description, or
* ``embargo_until``: the new end date of an embargo that is still active, or
* ``open`` (true: end the embargo now and open the files) with ``text``, a whole new description. ``{concept_doi}`` in it
  becomes the DOI of all versions.

``private: true`` keeps the texts of a record out of the public log: they are printed encrypted for ``reader.pem``.

MODE ``look`` reads only. ``test`` opens a draft, saves the change, compares and deletes the draft. ``publish`` does the same and
publishes the draft if the wanted field, and only that field, is different. The standard library and openssl are enough.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://zenodo.org/api/records"
HERE = Path(__file__).resolve().parent.parent / "zenodo" / "edits"
KEEP = ("access", "metadata", "custom_fields", "files", "media_files", "pids")


class Refused(Exception):
    """A check failed."""


def call(method, url, token, body=None):
    request = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method)
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Accept", "application/vnd.inveniordm.v1+json")
    request.add_header("User-Agent", "zenodo-edit/1.0")
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            text = reply.read().decode()
            return reply.status, json.loads(text) if text else {}
    except urllib.error.HTTPError as error:
        return error.code, {}


def need(method, url, token, body=None):
    status, data = call(method, url, token, body)
    if not 200 <= status < 300:
        raise Refused(f"{method} {url.replace(API, '')} answered {status}")
    return data


def show(entry, name, text):
    """Print a text, or its encrypted form for a private record."""
    if entry.get("private"):
        text = subprocess.run(["openssl", "smime", "-encrypt", "-aes256", "-outform", "PEM", str(HERE / "reader.pem")],
                              input=text.encode(), capture_output=True, check=True).stdout.decode()
    print(f"--- {entry['id']} {name}\n{text}\n--- end")


def changed(entry, draft):
    """The draft with the wanted change."""
    new = copy.deepcopy(draft)
    if "embargo_until" in entry:
        embargo = new.get("access", {}).get("embargo", {})
        if not embargo.get("active") or not embargo.get("until"):
            raise Refused("the record has no active embargo")
        if entry["embargo_until"] <= embargo["until"]:
            raise Refused(f"the embargo already ends on {embargo['until']}")
        embargo["until"] = entry["embargo_until"]
    if entry.get("open"):
        new["access"]["files"] = "public"
        new["access"]["embargo"] = {"active": False}
    text = entry.get("text", new["metadata"].get("description", ""))
    if "{concept_doi}" in text:
        doi = draft.get("parent", {}).get("pids", {}).get("doi", {}).get("identifier")
        if not doi:
            raise Refused("the record names no DOI for all versions")
        text = text.replace("{concept_doi}", doi)
    for old, to in entry.get("description", []):
        if text.count(old) != 1:
            raise Refused(f"a text to replace stands {text.count(old)} times, not once")
        text = text.replace(old, to)
    new["metadata"]["description"] = text
    if new == draft:
        raise Refused("nothing to change")
    return new


def differences(before, after):
    """Names of the kept parts that differ, one level deep."""
    out = []
    for part in KEEP:
        a, b = before.get(part) or {}, after.get(part) or {}
        for key in sorted(set(a) | set(b)):
            if a.get(key) != b.get(key):
                out.append(f"{part}.{key}")
    return out


def edit(entry, mode, token):
    url = f"{API}/{entry['id']}"
    live = need("GET", url, token)
    access = live.get("access", {})
    print(f"record {entry['id']}: access {json.dumps(access, sort_keys=True)}")
    if mode == "look":
        show(entry, "title and version", f"{live['metadata'].get('title')} | {live['metadata'].get('version')}")
        show(entry, "description", live["metadata"].get("description", ""))
        return
    if call("GET", f"{url}/draft", token)[0] == 200:
        raise Refused("the record has an open draft that this script did not make")
    draft = need("POST", f"{url}/draft", token)
    done = False
    try:
        want = changed(entry, draft)
        need("PUT", f"{url}/draft", token, {k: want[k] for k in KEEP if k in want})
        saved = need("GET", f"{url}/draft", token)
        if saved.get("errors"):
            raise Refused("Zenodo reports errors in the draft")
        expected = [name for name, keys in (("access.embargo", ("embargo_until", "open")), ("access.files", ("open",)), ("access.status", ("open",)), ("metadata.description", ("description", "text"))) if any(entry.get(k) for k in keys)]
        found = differences(draft, saved)
        print(f"record {entry['id']}: changed fields {found}")
        off = [name for name in differences(want, saved) if not (entry.get("open") and name in ("access.embargo", "access.status"))]
        if off:
            print(f"record {entry['id']}: saved otherwise than sent: {off}")
            if "metadata.description" in off and not entry.get("private"):
                x, y = want["metadata"]["description"], saved["metadata"].get("description", "")
                at = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
                print(f"record {entry['id']}: sent  {x[max(0, at - 60):at + 700]!r}")
                print(f"record {entry['id']}: saved {y[max(0, at - 60):at + 700]!r}")
        if entry.get("open") and (saved["access"].get("files") != "public" or saved["access"].get("embargo", {}).get("active")):
            raise Refused("the files are not open in the draft")
        if found != expected or off:
            raise Refused(f"expected only {expected}")
        if mode == "publish":
            need("POST", f"{url}/draft/actions/publish", token)
            done = True
    finally:
        if not done:
            print(f"record {entry['id']}: draft deleted, answer {call('DELETE', f'{url}/draft', token)[0]}")
    if done:
        now = need("GET", url, token)
        print(f"record {entry['id']}: published. access {json.dumps(now.get('access'), sort_keys=True)}; changed since before: {differences(live, now)}")
        if "description" in entry or "text" in entry:
            show(entry, "description", now["metadata"].get("description", ""))


def main():
    token, mode = os.environ.get("ZENODO_TOKEN", ""), os.environ.get("MODE", "look")
    if not token or mode not in ("look", "test", "publish"):
        sys.exit("ZENODO_TOKEN and MODE (look, test or publish) are needed")
    bad = 0
    for entry in json.loads((HERE / "plan.json").read_text(encoding="utf-8")):
        try:
            edit(entry, mode, token)
        except Refused as error:
            bad += 1
            print(f"record {entry['id']}: NOT DONE. {error}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
