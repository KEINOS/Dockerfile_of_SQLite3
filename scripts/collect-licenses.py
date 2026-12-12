#!/usr/bin/env python3
"""Archive the exact Alpine sources, recipes and license texts we redistribute."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

OUT = Path("/licensing")
WORK = Path("/tmp/license-sources")
OUT.mkdir()
WORK.mkdir()
APORTS = WORK / "aports"
subprocess.run(["git", "init", "--quiet", str(APORTS)], check=True)
subprocess.run(["git", "-C", str(APORTS), "remote", "add", "origin", "https://github.com/alpinelinux/aports.git"], check=True)
subprocess.run(["git", "-C", str(APORTS), "config", "remote.origin.promisor", "true"], check=True)
subprocess.run(["git", "-C", str(APORTS), "config", "remote.origin.partialclonefilter", "blob:none"], check=True)


def packages(database):
    for record in database.read_text().strip().split("\n\n"):
        fields = dict(line.split(":", 1) for line in record.splitlines() if ":" in line and line[1] == ":")
        yield {"name": fields["P"], "version": fields["V"], "arch": fields["A"],
               "license": fields["L"], "origin": fields["o"], "commit": fields["c"]}


def download(url, destination, missing_ok=False):
    result = subprocess.run(["curl", "--silent", "--show-error", "--fail", "--location", "--retry", "3",
                             "--write-out", "%{http_code}", "--output", str(destination), url],
                            stdout=subprocess.PIPE, text=True)
    if missing_ok and result.returncode == 22 and result.stdout == "404":
        return False
    result.check_returncode()
    return True


runtime = list(packages(Path("/runtime-installed")))
# Static libc/zlib and compiler runtime sources can differ from runtime APKs.
linked = [p for p in packages(Path("/build-installed")) if p["origin"] in {"musl", "zlib", "gcc"}]
origins = {}
for pkg in runtime + linked:
    key = (pkg["origin"], pkg["commit"])
    if key in origins:
        pkg["source"] = origins[key]
        continue
    origin, commit = key
    if not re.fullmatch(r"[a-zA-Z0-9+_.-]+", origin) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Invalid Alpine source identity")
    archive = WORK / f"{origin}-{commit}.tar.gz"
    # The official GitHub mirror avoids GitLab's CI-network access restrictions.
    # Fetch only trees and lazily retrieve this recipe's blobs at the exact APK commit.
    subprocess.run(["git", "-C", str(APORTS), "fetch", "--quiet", "--depth=1", "--filter=blob:none", "origin", commit], check=True)
    for repository in ("main", "community"):
        path = f"{repository}/{origin}"
        found = subprocess.check_output(["git", "-C", str(APORTS), "ls-tree", "--name-only", commit, path], text=True).strip()
        if found:
            subprocess.run(["git", "-C", str(APORTS), "archive", "--format=tar.gz", f"--output={archive}", commit, path], check=True)
            break
    else:
        raise ValueError(f"No aports recipe for {origin} at {commit}")
    recipe_root = WORK / f"{origin}-{commit}"
    recipe_root.mkdir()
    with tarfile.open(archive) as tf:
        tf.extractall(recipe_root, filter="data")
    recipes = list(recipe_root.rglob("APKBUILD"))
    if len(recipes) != 1:
        raise ValueError(f"Expected one APKBUILD for {origin}")
    recipe = recipes[0].parent
    destination = WORK / f"output-{origin}-{commit}"
    # srcpkg fetches and checks APKBUILD source hashes, and includes upstream sources,
    # Alpine patches, configuration, installation scripts, and the APKBUILD.
    environment = os.environ.copy()
    alpine_series = ".".join(Path("/alpine-release").read_text().strip().split(".")[:2])
    environment["DISTFILES_MIRROR"] = f"https://distfiles.alpinelinux.org/distfiles/v{alpine_series}"
    subprocess.run(["abuild", "-F", "-C", str(recipe), "-P", str(destination), "srcpkg"], check=True, env=environment)
    sources = list((destination / "src").glob("*.src.tar.gz"))
    if len(sources) != 1:
        raise ValueError(f"Expected one source archive for {origin}")
    version, revision = pkg["version"].rsplit("-r", 1)
    if sources[0].name != f"{origin}-{version}-{revision}.src.tar.gz":
        raise ValueError(f"Recipe version does not match installed package: {origin}")
    name = f"{origin}-{commit}.src.tar.gz"
    shutil.copyfile(sources[0], OUT / name)
    origins[key] = name
    pkg["source"] = name

licenses = OUT / "licenses"
licenses.mkdir()
for identifier in sorted({token for p in runtime + linked for token in re.findall(r"[A-Za-z0-9.+-]+", p["license"])} - {"AND", "OR", "WITH"}):
    download(f"https://raw.githubusercontent.com/spdx/license-list-data/main/text/{identifier}.txt", licenses / f"{identifier}.txt")

shutil.copyfile("/sqlite.tar.gz", OUT / "sqlite.tar.gz")
shutil.copyfile("/project-Dockerfile", OUT / "Dockerfile")
shutil.copyfile("/sqlite-version", OUT / "sqlite-version.txt")
shutil.copyfile("/alpine-release", OUT / "alpine-release.txt")
manifest = {"sqlite_sha256": hashlib.sha256((OUT / "sqlite.tar.gz").read_bytes()).hexdigest(),
            "packages": runtime, "static_link_inputs": linked,
            "sources": {name: hashlib.sha256((OUT / name).read_bytes()).hexdigest() for name in origins.values()}}
(OUT / "packages.json").write_text(json.dumps(manifest, indent=2) + "\n")
