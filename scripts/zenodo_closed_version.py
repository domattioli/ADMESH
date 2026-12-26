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
import urllib.error
import urllib.request
from pathlib import Path

from zenodo_release import HOST, OLD_IDENTITY, ReleaseError, call, fill_draft

PLAN = Path(__file__).resolve().parent.parent / "zenodo" / "edits" / "version.json"


def closed(record, until):
    """True if the files of a record stay closed until the given day."""
    access = record.get("access", {})
    embargo = access.get("embargo", {})
    return access.get("files") == "restricted" and bool(embargo.get("active")) and embargo.get("until") == until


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
    answer = call("POST", f"{HOST}/deposit/depositions/{plan['record']}/actions/newversion", token)
    draft = answer["links"]["latest_draft"].rstrip("/").rsplit("/", 1)[1]
    if draft == str(plan["record"]):
        raise ReleaseError("Zenodo made no new draft")
    url, published = f"{HOST}/deposit/depositions/{draft}", False
    try:
        old = call("GET", url, token)["metadata"]
        metadata = {k: v for k, v in old.items() if k not in OLD_IDENTITY}
        metadata.update(version=plan["version"], publication_date=plan["date"], description=plan["description"],
                        access_right="embargoed", embargo_date=plan["embargo_until"])
        metadata.update(plan.get("metadata", {}))
        with tempfile.TemporaryDirectory() as folder:
            files = []
            for address, digest in plan["files"]:
                path = Path(folder) / address.rsplit("/", 1)[1]
                path.write_bytes(urllib.request.urlopen(address, timeout=120).read())
                if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    raise ReleaseError(f"{path.name} has another sha256")
                files.append(path)
            fill_draft(draft, files, None, metadata, token)
        record = call("GET", f"{HOST}/records/{draft}/draft", token)
        print("access", json.dumps(record.get("access"), sort_keys=True))
        new = record["metadata"]
        print("changed", sorted(k for k in set(new) | set(before["metadata"]) if new.get(k) != before["metadata"].get(k)))
        print("rights", [r.get("id") or r.get("title") for r in new.get("rights", [])], "title", new.get("title"))
        if not closed(record, plan["embargo_until"]):
            raise ReleaseError("the files of the draft would not be closed")
        if mode == "publish":
            call("POST", f"{url}/actions/publish", token)
            published = True
            live = call("GET", f"{HOST}/records/{draft}", token)
            print(f"published: https://zenodo.org/records/{draft}, closed: {closed(live, plan['embargo_until'])}")
    finally:
        if not published:
            if call("GET", url, token).get("submitted"):
                print(f"record {draft} is published; it was not deleted")
            else:
                call("DELETE", url, token)
                print(f"draft {draft} deleted; nothing was published")


def main():
    try:
        run(json.loads(PLAN.read_text(encoding="utf-8")), os.environ.get("MODE", "test"), os.environ.get("ZENODO_TOKEN", ""))
    except (ReleaseError, urllib.error.URLError, KeyError) as error:
        sys.exit(f"error: {error!r}")


if __name__ == "__main__":
    main()
