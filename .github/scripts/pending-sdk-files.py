"""Print SDK artifacts missing from the registry, refusing conflicting uploads."""

import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen


def metadata(url):
    try:
        with urlopen(url, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 404:
            return {}
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry", choices=["pypi", "npm"])
    parser.add_argument("version")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    version = args.version
    if args.registry == "pypi":
        data = metadata("https://pypi.org/pypi/hanafubuki-extension/json")
        known = {
            file["filename"]: file["digests"]["sha256"]
            for file in data.get("releases", {}).get(version, [])
        }
        prefix = f"hanafubuki_extension-{version}"
        names = [prefix + "-py3-none-any.whl", prefix + ".tar.gz"]
    else:
        data = metadata(
            f"https://registry.npmjs.org/@hanafubuki%2Fextension-sdk/{version}"
        )
        names = [f"hanafubuki-extension-sdk-{version}.tgz"]
        known = {names[0]: data["dist"]["integrity"]} if data else {}

    for name in names:
        path = args.directory / name
        artifact = path.read_bytes()
        if args.registry == "pypi":
            digest = hashlib.sha256(artifact).hexdigest()
        else:
            digest = (
                "sha512-" + base64.b64encode(hashlib.sha512(artifact).digest()).decode()
            )
        if name not in known:
            print(path)
        elif known[name] != digest:
            sys.exit(f"{name} already exists with a different digest")
        else:
            print(f"Already published: {name} ({digest})", file=sys.stderr)


if __name__ == "__main__":
    main()
