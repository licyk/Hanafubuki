"""Verify that an earlier successful desktop publication matches an SDK recovery."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re


_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z ")
_RECEIPT_KEYS = {"version", "commit", "artifactCount", "remoteFileCount", "providers"}


def verify(log: str, version: str, commit: str) -> None:
    # GitHub prefixes every line of the canonical JSON CLI result with a timestamp.
    # Do not print the surrounding job log; only the validated receipt identity.
    receipts = []
    pending: list[str] | None = None
    for raw in log.splitlines():
        line = _TIMESTAMP.sub("", raw, count=1)
        if line == "{":
            pending = [line]
        elif pending is not None:
            pending.append(line)
            if line == "}":
                try:
                    candidate = json.loads("\n".join(pending))
                except json.JSONDecodeError:
                    pass
                else:
                    if isinstance(candidate, dict) and set(candidate) == _RECEIPT_KEYS:
                        receipts.append(candidate)
                pending = None
    if len(receipts) != 1:
        raise ValueError("expected exactly one prior desktop publication receipt")
    receipt = receipts[0]
    if receipt["version"] != version or receipt["commit"] != commit:
        raise ValueError("earlier desktop publication does not match the requested version and source commit")
    if receipt["providers"] != ["huggingface", "modelscope"]:
        raise ValueError("earlier desktop publication did not complete both providers")
    for key in ("artifactCount", "remoteFileCount"):
        if type(receipt[key]) is not int or receipt[key] <= 0:
            raise ValueError(f"earlier desktop publication has invalid {key}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("version")
    parser.add_argument("commit")
    args = parser.parse_args()
    if not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", args.version):
        parser.error("version must be stable X.Y.Z")
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        parser.error("commit must be a full lowercase Git SHA")
    try:
        verify(args.log.read_text(encoding="utf-8"), args.version, args.commit)
    except (OSError, UnicodeError, ValueError) as error:
        parser.error(str(error))
    print(f"Earlier desktop publication verified for {args.version} at {args.commit}.")


if __name__ == "__main__":
    main()
