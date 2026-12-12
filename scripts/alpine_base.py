"""Resolve the current Alpine index and the matching architecture's manifest."""
import json
import re
import subprocess


def current_index():
    return json.loads(subprocess.check_output([
        "docker", "buildx", "imagetools", "inspect", "alpine:latest",
        "--format", "{{json .Manifest}}"], text=True))


def digests(index, platform):
    if index.get("mediaType") not in {
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
    }:
        raise ValueError("Expected a multi-platform Alpine index, not a child image")
    selected = []
    for item in index["manifests"]:
        info = item.get("platform", {})
        name = "/".join(info.get(key, "") for key in ("os", "architecture"))
        variant = info.get("variant")
        if variant and not (name == "linux/arm64" and variant == "v8"):
            name += "/" + variant
        if name == platform:
            selected.append(item["digest"])
    if len(selected) != 1:
        raise ValueError(f"Expected one Alpine manifest for {platform}")
    values = [index["digest"], selected[0]]
    if any(not re.fullmatch(r"sha256:[0-9a-f]{64}", value) for value in values):
        raise ValueError("Invalid Alpine digest")
    return [value.removeprefix("sha256:") for value in values]
