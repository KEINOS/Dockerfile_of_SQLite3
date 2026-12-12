#!/usr/bin/env python3
"""Create exact package exceptions only after checking their embedded sources."""
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alpine_base import current_index, current_release, digests


ACCEPTANCE = Path(__file__).resolve().parents[1] / "policies/accepted-packages.json"


def policy(root, platform, index, release, acceptance=None):
    digests(index, platform)  # Reject unsupported or missing target platforms.
    accepted = json.loads((acceptance or ACCEPTANCE).read_text())["packages"]
    approved = {(p["scope"], p["name"], p["origin"], p["license"]) for p in accepted}
    data = json.loads((root / "packages.json").read_text())
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", release):
        raise ValueError("Invalid official Alpine release")
    if (root / "alpine-release.txt").read_text().strip() != release:
        raise ValueError("Image distribution does not match official latest Alpine")
    for scope in ("packages", "static_link_inputs"):
        for pkg in data[scope]:
            if (scope, pkg["name"], pkg["origin"], pkg["license"]) not in approved:
                raise ValueError(f"Unapproved package/origin/license: {scope}: {pkg['name']} ({pkg['license']})")
            expected_arch = {"linux/amd64": "x86_64", "linux/arm64": "aarch64",
                             "linux/arm/v7": "armv7", "linux/arm/v6": "armhf"}[platform]
            if pkg["arch"] != expected_arch:
                raise ValueError(f"Package architecture mismatch: {pkg['name']}")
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
            "allowed_distros_only": True,
            "allowed_distros": [{"name": "alpine", "version": ".".join(release.split(".")[:2])}]}},
        # Scout currently compares a child digest against the latest index digest.
        # Replace that check with the platform-aware provenance policy below.
        {"name": "no-stale-base-images", "enabled": False},
        {"name": "latest-alpine-platform", "config": {
            "digests_by_platform": {p: digests(index, p) for p in
                ("linux/amd64", "linux/arm64", "linux/arm/v7", "linux/arm/v6")},
            "platform": platform}}
    ]}


if __name__ == "__main__":
    index = current_index()
    platform = sys.argv[2]
    json.dump(policy(Path(sys.argv[1]), platform, index, current_release(index, platform)), sys.stdout, indent=2)
    print()
