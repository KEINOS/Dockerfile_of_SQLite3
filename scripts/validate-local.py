#!/usr/bin/env python3
"""Validate an existing multi-platform OCI layout without recompiling SQLite."""
import argparse
import hashlib
import importlib.util
import io
import json
import subprocess
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = {"amd64": "linux/amd64", "arm64": "linux/arm64", "armv7": "linux/arm/v7", "armv6": "linux/arm/v6"}


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


extractor = load("extract-licensing")
policy = load("scout-policy")


def platform_index(layout, document, platform):
    for descriptor in document.get("manifests", []):
        child = json.loads(extractor.blob(layout, descriptor).read_text())
        if "manifests" in child:
            found = platform_index(layout, child, platform)
            if found is not None:
                return found
        else:
            config = json.loads(extractor.blob(layout, child["config"]).read_text())
            name = "/".join(config.get(key, "") for key in ("os", "architecture"))
            if config.get("variant"):
                name += "/" + config["variant"]
            if name == platform:
                # Keep the image bytes and all its attestations unchanged.
                selected = [descriptor] + [d for d in document["manifests"]
                    if d.get("annotations", {}).get("vnd.docker.reference.digest") == descriptor["digest"]]
                return {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json", "manifests": selected}
    return None


def import_platform(layout, platform, tag, log):
    document = platform_index(layout, json.loads((layout / "index.json").read_text()), platform)
    if document is None:
        raise ValueError(f"Missing OCI platform: {platform}")
    data = json.dumps(document, separators=(",", ":")).encode()
    checksum = hashlib.sha256(data).hexdigest()
    index = {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json", "manifests": [{
        "mediaType": document["mediaType"], "digest": "sha256:" + checksum, "size": len(data),
        "annotations": {"io.containerd.image.name": "docker.io/library/" + tag,
                        "org.opencontainers.image.ref.name": tag.split(":", 1)[1]}}]}
    needed = {}

    def collect(descriptor):
        if descriptor["digest"] in needed:
            return
        path = extractor.blob(layout, descriptor)
        needed[descriptor["digest"]] = path
        if "manifest" in descriptor.get("mediaType", "") or "index" in descriptor.get("mediaType", ""):
            child = json.loads(path.read_text())
            for item in child.get("manifests", []) + child.get("layers", []):
                collect(item)
            if "config" in child:
                collect(child["config"])

    for descriptor in document["manifests"]:
        collect(descriptor)
    with log.open("w") as output:
        process = subprocess.Popen(["docker", "load"], stdin=subprocess.PIPE, stdout=output, stderr=subprocess.STDOUT)
        try:
            with tarfile.open(fileobj=process.stdin, mode="w|") as archive:
                for name, content in [("oci-layout", b'{"imageLayoutVersion":"1.0.0"}'),
                                      ("index.json", json.dumps(index).encode()),
                                      ("blobs/sha256/" + checksum, data)]:
                    member = tarfile.TarInfo(name)
                    member.size = len(content)
                    archive.addfile(member, io.BytesIO(content))
                for digest, path in needed.items():
                    archive.add(path, arcname="blobs/" + digest.replace(":", "/"), recursive=False)
        finally:
            process.stdin.close()
        if process.wait() != 0:
            raise RuntimeError(log.read_text())


def check(command, log, expected=0):
    result = subprocess.run(command, capture_output=True, text=True)
    log.write_text(result.stdout + "\n" + result.stderr)
    if result.returncode != expected:
        raise RuntimeError(f"Check failed ({result.returncode}, expected {expected}): {log}\n{result.stdout}\n{result.stderr}")
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layout", type=Path)
    parser.add_argument("--scout", help="Optional standalone Scout binary; defaults to docker scout")
    args = parser.parse_args()
    output = Path(tempfile.mkdtemp(prefix="codex-sqlite-check.", dir="/private/tmp" if Path("/private/tmp").is_dir() else None))
    print(f"Validation reports: {output}", flush=True)
    scout = [args.scout] if args.scout else ["docker", "scout"]
    latest = policy.current_index()
    reference = None
    for name, platform in PLATFORMS.items():
        licensing = output / name
        extractor.extract(args.layout, platform, licensing)
        version = " ".join((licensing / "sqlite-version.txt").read_text().split()[:4])
        if reference is None:
            reference = version
        if version != reference:
            raise ValueError("SQLite source ID differs between platforms")
        config = output / (name + "-policy.json")
        config.write_text(json.dumps(policy.policy(licensing, platform, latest)))
        tag = "sqlite3:local-policy-" + name
        # Scout's local image inspector selects the native child of a full index.
        # A single-platform view avoids that bug and preserves SBOM/provenance.
        import_platform(args.layout, platform, tag, output / (name + "-load.log"))
        for group, extra in [("standard", []), ("freshness", ["--policy-file", str(ROOT / "policies/latest-alpine.rego")])]:
            report = check(scout + ["policy", "local://" + tag, "--platform", platform, "--policy-config", str(config), "--exit-code"] + extra,
                           output / (name + "-" + group + ".log"))
            print(platform, next(line for line in report.splitlines() if "Policy status" in line), flush=True)
        check(["docker", "run", "--rm", "--platform", platform, "--network", "none", "--read-only", "--tmpfs", "/tmp",
               "--cap-drop", "ALL", "--security-opt", "no-new-privileges", tag, "/run-test.sh"], output / (name + "-smoke.log"))
        print(platform, "runtime smoke: pass", flush=True)
    print("All four platforms passed source, standard policy, freshness, and runtime checks.", flush=True)


if __name__ == "__main__":
    main()
