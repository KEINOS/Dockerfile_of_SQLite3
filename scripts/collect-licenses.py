#!/usr/bin/env python3
"""Archive the exact Alpine sources, recipes and license texts we redistribute."""
import hashlib
import json
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

OUT = Path("/licensing")
WORK = Path("/tmp/license-sources")
OUT.mkdir()
WORK.mkdir()


def packages(database):
    for record in database.read_text().strip().split("\n\n"):
        fields = dict(line.split(":", 1) for line in record.splitlines() if ":" in line and line[1] == ":")
        yield {"name": fields["P"], "version": fields["V"], "arch": fields["A"],
               "license": fields["L"], "origin": fields["o"], "commit": fields["c"]}


def download(url, destination):
    subprocess.run(["curl", "--fail", "--location", "--retry", "3", "--output", str(destination), url], check=True)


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
    # Archive only this package directory, at the commit recorded in the installed APK.
    download(f"https://gitlab.alpinelinux.org/alpine/aports/-/archive/{commit}/aports.tar.gz?path=main/{origin}", archive)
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
    subprocess.run(["abuild", "-F", "-C", str(recipe), "-P", str(destination), "srcpkg"], check=True)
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
