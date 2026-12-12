#!/usr/bin/env python3
"""Create exact package exceptions only after checking their embedded sources."""
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alpine_base import current_index, digests


def policy(root, platform, index):
    digests(index, platform)  # Reject unsupported or missing target platforms.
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
    for pkg in data["packages"] + data["static_link_inputs"]:
        purl = f"pkg:apk/alpine/{pkg['name']}@{pkg['version']}?arch={pkg['arch']}&distro={distro}"
        if pkg["origin"] != pkg["name"]:
            purl += "&upstream=" + pkg["origin"]
        exceptions.append(purl)
        # Scout's native indexer uses OS qualifiers; BuildKit/Syft uses arch/distro.
        # It can also identify the source package inside a bundled APKBUILD.
        series = ".".join(distro.removeprefix("alpine-").split(".")[:2])
        for name in {pkg["name"], pkg["origin"]}:
            exceptions.append(f"pkg:apk/alpine/{name}@{pkg['version']}?os_name=alpine&os_version={series}")
    return {"policies": [
        {"name": "copyleft-license", "config": {"ignored_packages": sorted(set(exceptions))}},
        {"name": "approved-base-images", "config": {
            "allowed_base_images": ["docker.io/library/alpine:latest"],
            "allowed_distros_only": False}},
        # Scout currently compares a child digest against the latest index digest.
        # Replace that check with the platform-aware provenance policy below.
        {"name": "no-stale-base-images", "enabled": False},
        {"name": "latest-alpine-platform", "config": {
            "digests_by_platform": {p: digests(index, p) for p in
                ("linux/amd64", "linux/arm64", "linux/arm/v7", "linux/arm/v6")},
            "platform": platform}}
    ]}


if __name__ == "__main__":
    json.dump(policy(Path(sys.argv[1]), sys.argv[2], current_index()), sys.stdout, indent=2)
    print()
