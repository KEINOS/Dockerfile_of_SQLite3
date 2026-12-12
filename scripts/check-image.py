#!/usr/bin/env python3
"""Evaluate a published image with default and reviewed project Scout policies."""
import argparse
import hashlib
import importlib.util
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("scout_policy", ROOT / "scripts/scout-policy.py")
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


STANDARD = {"approved-base-images", "copyleft-license", "default-non-root-user",
            "fixable-vulnerabilities", "high-profile-vulnerabilities", "supply-chain-attestations"}


def evaluate(scout, image, platform, output, config):
    """Check structured results; preserve partial evidence before stopping on errors."""
    results = {}
    for group, expected, extra in [
        ("defaults", STANDARD | {"no-stale-base-images"}, []),
        ("project-standard", STANDARD, ["--policy-config", str(config)]),
        ("project-freshness", {"latest-alpine-platform"}, ["--policy-config", str(config),
                               "--policy-file", str(ROOT / "policies/latest-alpine.rego")]),
    ]:
        detail = output / (group + "-result.json")
        result = subprocess.run(scout + ["policy", image, "--platform", platform, "--exit-code",
                                        "--result-file", str(detail)] + extra,
                                capture_output=True, text=True)
        (output / (group + ".log")).write_text(result.stdout + "\n" + result.stderr)
        status = next((line.strip() for line in result.stdout.splitlines() if "Policy status" in line), "")
        entry = {"exit_code": result.returncode, "status": status}
        error = None
        if result.returncode not in (0, 2):
            error = "execution failed"
        else:
            try:
                policies = json.loads(detail.read_text())
                if not isinstance(policies, dict) or not expected.issubset(policies):
                    raise ValueError("Required policy IDs missing")
                entry["policies"] = {name: item.get("pass") for name, item in policies.items()}
                entry["passed"] = result.returncode == 0 and all(value is True for value in entry["policies"].values())
            except (OSError, ValueError, AttributeError) as exc:
                error = "invalid structured policy results: " + str(exc)
        if error:
            entry["error"] = error
        results[group] = entry
        (output / "results.json").write_text(json.dumps(results, indent=2) + "\n")
        if error:
            raise RuntimeError(f"Scout {group} {error}: see {output / (group + '.log')}")
        print(group + ": " + (status or str(entry["policies"])), flush=True)
    return all(results[name]["passed"] for name in ("project-standard", "project-freshness"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", default="keinos/sqlite3:latest")
    parser.add_argument("--platform", required=True,
                        choices=["linux/amd64", "linux/arm64", "linux/arm/v7", "linux/arm/v6"])
    parser.add_argument("--output", type=Path, help="New or empty report directory")
    parser.add_argument("--scout", help="Standalone Scout binary; defaults to docker scout")
    args = parser.parse_args()
    output = args.output or Path(tempfile.mkdtemp(prefix="codex-sqlite-scout."))
    output = output.resolve()
    if output.exists() and any(output.iterdir()):
        parser.error("--output must be a new or empty directory")
    output.mkdir(parents=True, exist_ok=True)
    scout = [args.scout] if args.scout else ["docker", "scout"]
    print(f"Reports: {output}", flush=True)
    # Freeze the registry index before pulling or creating anything. Never execute the image.
    index = json.loads(subprocess.check_output([
        "docker", "buildx", "imagetools", "inspect", args.image,
        "--format", "{{json .Manifest}}"], text=True))
    child = policy.digests(index, args.platform)[1]
    repository = args.image.split("@", 1)[0]
    if ":" in repository.rsplit("/", 1)[-1]:
        repository = repository.rsplit(":", 1)[0]
    image = repository + "@" + index["digest"]
    container = subprocess.check_output([
        "docker", "create", "--pull=always", "--platform", args.platform, image], text=True).strip()
    try:
        subprocess.run(["docker", "cp", container + ":/usr/share/sqlite3/licensing", str(output / "licensing")], check=True)
    finally:
        subprocess.run(["docker", "rm", container], check=True, stdout=subprocess.DEVNULL)
    latest = policy.current_index()
    release = policy.current_release(latest, args.platform)
    config = output / "policy.json"
    config.write_text(json.dumps(policy.policy(output / "licensing", args.platform, latest, release), indent=2) + "\n")
    version = subprocess.check_output(scout + ["version"], text=True)
    (output / "scout-version.log").write_text(version)
    metadata = {
        "image": image, "platform": args.platform, "child": "sha256:" + child,
        "scout_version": "\n".join(line for line in version.splitlines()
                                    if line.startswith(("version:", "git commit:"))),
        "official_alpine_index": latest["digest"], "official_alpine_release": release,
        "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest(),
        "acceptance_sha256": hashlib.sha256(policy.ACCEPTANCE.read_bytes()).hexdigest(),
        "freshness_policy_sha256": hashlib.sha256((ROOT / "policies/latest-alpine.rego").read_bytes()).hexdigest(),
    }
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(f"Image: {image} ({args.platform}, child sha256:{child})", flush=True)
    passed = evaluate(scout, "registry://" + image, args.platform, output, config)
    print("Default results are diagnostic; both project groups are required. Sources/notices do not certify legal compliance.")
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
