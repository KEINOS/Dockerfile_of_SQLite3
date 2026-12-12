#!/usr/bin/env python3
"""Create exact package exceptions only after checking their embedded sources."""
import hashlib
import json
import re
import sys
from pathlib import Path


def policy(root):
    data = json.loads((root / "packages.json").read_text())
    if hashlib.sha256((root / "sqlite.tar.gz").read_bytes()).hexdigest() != data["sqlite_sha256"]:
        raise ValueError("SQLite source checksum mismatch")
    for source, checksum in data["sources"].items():
        if Path(source).name != source or not source.endswith(".src.tar.gz"):
            raise ValueError("Invalid source archive path")
        if hashlib.sha256((root / source).read_bytes()).hexdigest() != checksum:
            raise ValueError(f"Source checksum mismatch: {source}")
    distro = "alpine-" + (root / "alpine-release.txt").read_text().strip()
    exceptions = []
    for pkg in data["packages"] + data["static_link_inputs"]:
        if pkg["source"] not in data["sources"]:
            raise ValueError(f"Missing sources for {pkg['name']}")
        for identifier in set(re.findall(r"[A-Za-z0-9.+-]+", pkg["license"])) - {"AND", "OR", "WITH"}:
            if not (root / "licenses" / f"{identifier}.txt").is_file():
                raise ValueError(f"Missing license text: {identifier}")
    for pkg in data["packages"]:
        purl = f"pkg:apk/alpine/{pkg['name']}@{pkg['version']}?arch={pkg['arch']}&distro={distro}"
        if pkg["origin"] != pkg["name"]:
            purl += "&upstream=" + pkg["origin"]
        exceptions.append(purl)
    return {"policies": [
        {"name": "copyleft-license", "config": {"ignored_packages": exceptions}},
        {"name": "approved-base-images", "config": {
            "allowed_base_images": ["docker.io/library/alpine:latest"],
            "allowed_distros_only": False}}
    ]}


if __name__ == "__main__":
    json.dump(policy(Path(sys.argv[1])), sys.stdout, indent=2)
    print()
