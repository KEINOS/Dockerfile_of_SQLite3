#!/usr/bin/env python3
"""Read license materials from the actual built OCI image, without executing it."""
import hashlib
import json
import sys
import tarfile
from pathlib import Path


def blob(layout, descriptor):
    algorithm, checksum = descriptor["digest"].split(":", 1)
    if algorithm != "sha256" or len(checksum) != 64 or any(c not in "0123456789abcdef" for c in checksum):
        raise ValueError("Unsupported blob digest")
    path = layout / "blobs" / algorithm / checksum
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
            raise ValueError("OCI blob checksum mismatch")
    return path


def manifests(layout, document):
    for descriptor in document.get("manifests", []):
        child = json.loads(blob(layout, descriptor).read_text())
        if "manifests" in child:
            yield from manifests(layout, child)
        else:
            config = json.loads(blob(layout, child["config"]).read_text())
            platform = "/".join(config.get(key, "") for key in ("os", "architecture"))
            if config.get("variant"):
                platform += "/" + config["variant"]
            yield platform, child


def extract(layout, platform, destination):
    images = [doc for name, doc in manifests(layout, json.loads((layout / "index.json").read_text())) if name == platform]
    if len(images) != 1:
        raise ValueError(f"Expected one image for {platform}, found {len(images)}")
    destination.mkdir(parents=True)
    prefix = "usr/share/sqlite3/licensing/"
    for layer in images[0]["layers"]:
        with tarfile.open(blob(layout, layer), "r:*") as tf:
            for member in tf:
                name = member.name.removeprefix("./")
                if name.startswith(prefix) and name != prefix:
                    member.name = name[len(prefix):]
                    tf.extract(member, destination, filter="data")
    if not (destination / "packages.json").is_file():
        raise ValueError("Image does not contain licensing metadata")


if __name__ == "__main__":
    extract(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
