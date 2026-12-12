"""Resolve the current Alpine index and the matching architecture's manifest."""
import io
import json
import re
import subprocess
import tarfile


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


def current_release(index, platform):
    """Read official latest Alpine by its selected immutable child, without execution."""
    child = digests(index, platform)[1]
    container = subprocess.check_output([
        "docker", "create", "--pull=always", "--platform", platform,
        "docker.io/library/alpine@sha256:" + child], text=True).strip()
    try:
        data = subprocess.check_output(["docker", "cp", container + ":/etc/alpine-release", "-"])
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            members = archive.getmembers()
            if len(members) != 1 or not members[0].isfile() or members[0].size > 128:
                raise ValueError("Invalid official Alpine release file")
            release = archive.extractfile(members[0]).read().decode().strip()
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", release):
            raise ValueError("Invalid official Alpine release")
        return release
    finally:
        subprocess.run(["docker", "rm", container], check=True, stdout=subprocess.DEVNULL)
