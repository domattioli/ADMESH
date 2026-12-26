#!/usr/bin/env python3
"""Add a new version, with closed files, to a record that is under an embargo.

``zenodo/edits/version.json`` names the record, the version, the date, the end of the embargo, the description and the files
(address and sha256). MODE ``test`` makes the draft, checks it and deletes it. ``publish`` publishes it: a published version cannot be
deleted. Both stop if the draft would show its files before the embargo ends.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import zenodo_release
from zenodo_release import HOST, ReleaseError

PLAN = Path(__file__).resolve().parent.parent / "zenodo" / "edits" / "version.json"


def call(method, url, token, body=None, raw=None, send=zenodo_release.call):
    """``zenodo_release.call``, tried again when the server has a fault. Making a draft and publishing are sent once."""
    tries = 1 if "/actions/" in url else 5
    for left in range(tries - 1, -1, -1):
        try:
            return send(method, url, token, body, raw)
        except ReleaseError as error:
            if not left or not any(f"-> {code}:" in str(error) for code in (500, 502, 503, 504)):
                raise
            print(f"{method} {url} failed in the server, tried again")
            time.sleep(10)


def drop_leftover(draft, record, token):
    """Delete an unpublished draft that an earlier run of this script left behind."""
    found = call("GET", f"{HOST}/records/{draft}/draft", token)
    if found.get("is_published") or found.get("parent", {}).get("id") != record.get("parent", {}).get("id"):
        raise ReleaseError(f"{draft} is not an unpublished draft of this record")
    call("DELETE", f"{HOST}/records/{draft}/draft", token)
    print(f"leftover draft {draft} deleted")


def closed(record, until):
    """True if the files of a record stay closed until the given day."""
    access = record.get("access", {})
    embargo = access.get("embargo", {})
    return access.get("files") == "restricted" and bool(embargo.get("active")) and embargo.get("until") == until


def upload(draft, paths, token):
    """Replace the files of the draft and compare what Zenodo stored."""
    base = f"{HOST}/records/{draft}/draft/files"
    for old in call("GET", base, token).get("entries", []):
        call("DELETE", f"{base}/{urllib.parse.quote(old['key'], safe='')}", token)
    for path in paths:
        key = urllib.parse.quote(path.name, safe="")
        call("POST", base, token, [{"key": path.name}])
        call("PUT", f"{base}/{key}/content", token, raw=path.read_bytes())
        call("POST", f"{base}/{key}/commit", token)
    sent = {p.name: "md5:" + hashlib.md5(p.read_bytes()).hexdigest() for p in paths}
    if {e["key"]: e.get("checksum") for e in call("GET", base, token)["entries"]} != sent:
        raise ReleaseError("the stored files differ")
    print("files", sorted(sent))


def run(plan, mode, token):
    if mode not in ("test", "publish") or not token:
        raise ReleaseError("MODE (test or publish) and ZENODO_TOKEN are needed")
    before = call("GET", f"{HOST}/records/{plan['record']}", token)
    if before["metadata"].get("version", "").removeprefix("v") == plan["version"]:
        raise ReleaseError("Zenodo already has this version")
    if not closed(before, plan["embargo_until"]):
        raise ReleaseError("the record is not under the expected embargo")
    if before.get("versions", {}).get("is_latest") is False:
        raise ReleaseError("the record is not the newest version")
    if plan.get("leftover_draft"):
        drop_leftover(plan["leftover_draft"], before, token)
    answer = call("POST", f"{HOST}/deposit/depositions/{plan['record']}/actions/newversion", token)
    draft = answer["links"]["latest_draft"].rstrip("/").rsplit("/", 1)[1]
    if draft == str(plan["record"]):
        raise ReleaseError("Zenodo made no new draft")
    url, published = f"{HOST}/deposit/depositions/{draft}", False
    try:
        with tempfile.TemporaryDirectory() as folder:
            files = []
            for address, digest in plan["files"]:
                path = Path(folder) / address.rsplit("/", 1)[1]
                path.write_bytes(urllib.request.urlopen(address, timeout=120).read())
                if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    raise ReleaseError(f"{path.name} has another sha256")
                files.append(path)
            upload(draft, files, token)
        here = f"{HOST}/records/{draft}/draft"
        want = call("GET", here, token)
        want["access"] = before["access"]
        want["metadata"] = {**before["metadata"], "version": plan["version"], "publication_date": plan["date"], "description": plan["description"]}
        call("PUT", here, token, {k: want[k] for k in ("access", "files", "metadata", "custom_fields", "pids") if k in want})
        record = call("GET", here, token)
        if record.get("errors"):
            raise ReleaseError(f"Zenodo reports errors in the draft: {record['errors']}")
        print("access", json.dumps(record.get("access"), sort_keys=True))
        new = record["metadata"]
        changed = sorted(k for k in set(new) | set(before["metadata"]) if new.get(k) != before["metadata"].get(k))
        print("changed", changed)
        print("authors", len(new.get("creators", [])), "rights", [r.get("id") or r.get("title") for r in new.get("rights", [])], "title", new.get("title"))
        if set(changed) - {"version", "publication_date", "description", "identifiers"}:
            raise ReleaseError("more changed than the version, the date and the text")
        if not closed(record, plan["embargo_until"]):
            raise ReleaseError("the files of the draft would not be closed")
        if mode == "publish":
            call("POST", f"{url}/actions/publish", token)
            published = True
            live = call("GET", f"{HOST}/records/{draft}", token)
            print(f"published: https://zenodo.org/records/{draft}, closed: {closed(live, plan['embargo_until'])}")
    finally:
        if not published:
            print("not published:", repr(sys.exc_info()[1])[:500])
            if call("GET", f"{HOST}/records/{draft}/draft", token).get("is_published"):
                print(f"record {draft} is published; it was not deleted")
            else:
                call("DELETE", f"{HOST}/records/{draft}/draft", token)
                print(f"draft {draft} deleted; nothing was published")


def main():
    try:
        run(json.loads(PLAN.read_text(encoding="utf-8")), os.environ.get("MODE", "test"), os.environ.get("ZENODO_TOKEN", ""))
    except (ReleaseError, urllib.error.URLError, KeyError) as error:
        sys.exit(f"error: {error!r}")


if __name__ == "__main__":
    main()
