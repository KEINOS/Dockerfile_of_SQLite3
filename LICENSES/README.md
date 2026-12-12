# Licenses and Corresponding Sources

This project intentionally builds the latest SQLite release on `alpine:latest` to detect compatibility failures early. Copyleft software is permitted; its distribution requirements still apply. A Scout package exception is not a declaration that every legal obligation has been audited automatically.

The Dockerfile and project scripts are MIT licensed. SQLite is public domain. Alpine packages retain their own licenses; the image is not uniformly MIT licensed.

## Information Included in Every Image

`/usr/share/sqlite3/licensing/` contains:

- `packages.json`: exact installed Alpine packages, versions, architectures, license expressions, aports commits, source archive names, and SHA-256 checksums.
- `*.src.tar.gz`: corresponding upstream source files, Alpine patches, configuration, installation scripts, and APKBUILD recipes, collected at each installed package's recorded aports commit. `abuild srcpkg` verifies the source checksums in the recipe before packaging.
- `licenses/`: SPDX license texts for the recorded Alpine license expressions. Copyright and additional notices remain in the corresponding source archives.
- `sqlite.tar.gz` and `sqlite-version.txt`: the actual SQLite source input and resulting CLI version.
- `Dockerfile`: this project's build instructions, including the SQLite static link command.
- `alpine-release.txt`: the actual runtime distribution version.
- `project/`: this document and repository license materials.

Sources for musl, zlib, and GCC from the build stage are included as well because the SQLite executable is statically linked. Other build-only applications are not installed in the final image. The historical GPL-3.0-or-later text is retained; the current package inventory is authoritative for each image.

Retrieve the materials without starting a container:

```sh
container=$(docker create keinos/sqlite3:latest)
docker cp "$container:/usr/share/sqlite3/licensing" ./sqlite3-licensing
docker rm "$container"
```

For an older release, use the image digest instead of `latest`. Each image carries its own sources; this does not depend on an upstream download remaining available after publication. To rebuild an Alpine package, extract its source archive and use Alpine's `abuild` with the included APKBUILD and an appropriate Alpine build environment. Preserve the archives and notices when redistributing the image.

## Docker Scout Policy

`policies/accepted-packages.json` records reviewed scope, package name, origin, and exact SPDX license expression combinations. Versions are deliberately not pinned. New packages, origins, scope changes, and license-expression changes fail policy generation and require an explicit review of this file. Do not regenerate the acceptance list automatically from a new image.

`scripts/scout-policy.py` checks these approvals, target architecture, embedded source archive hashes, and license texts before generating version-, architecture-, and distribution-specific package exceptions. Source collection fails the build when a recipe, source checksum, or license text cannot be obtained. These checks provide distribution materials and a review gate; they do not automatically establish that every legal obligation has been met.

The approved-base policy permits only `docker.io/library/alpine:latest` and keeps distribution checking enabled. The generator resolves the official latest Alpine index, reads `/etc/alpine-release` from the selected immutable official child without executing it, and permits only that Alpine series. The candidate must report the same release. This replaces Docker's curated distribution list with a narrow independently derived allowance while retaining latest-release testing. Attestations, non-root execution, vulnerability checks, and the actual SBOM licenses remain enabled.

Base freshness is enforced by `policies/latest-alpine.rego`. The current Scout built-in freshness check reports an up-to-date amd64 child digest as stale when comparing it against the multi-platform index. Its replacement checks the actual SLSA provenance against the current `alpine:latest` index and the child manifest for the requested platform; a different architecture, stale digest, missing platform, or missing provenance fails. No architecture-specific digest is hard-coded.

Both policy steps must pass: six standard Scout policies and this platform-aware freshness policy. Supplying a custom policy file makes Scout evaluate that custom set separately, so one invocation must not be used as a substitute for the other.

The same generated policy must be supplied to Scout in pull requests and deployment. Running Scout without it evaluates Docker's generic defaults, which prohibit copyleft packages and may lag newly released Alpine versions. CI records these default results separately as diagnostics, with project gates clearly labelled. It must not describe a configured pass as a default-policy pass.

For published images, use the [README Scout example](../README.md#evaluate-the-image-with-docker-scout). The helper freezes the image index, extracts materials for the requested target, generates the reviewed configuration, and runs defaults plus both required project groups. It saves evaluator/policy identities and all result codes. No consumer policy is automatically changed by a pull.

## Local Validation Before Pushing

Build and test locally before pushing a batch of changes; avoid using repeated CI builds as an implementation loop. For policy-only changes, reuse an existing OCI export instead of recompiling SQLite.

With a multi-platform builder available:

```sh
validation_dir=$(mktemp -d)
docker buildx build --pull \
  --platform linux/amd64,linux/arm64,linux/arm/v7,linux/arm/v6 \
  --sbom=true --provenance=mode=max --tag sqlite3:local \
  --output "type=oci,dest=$validation_dir/image.tar" .
mkdir "$validation_dir/oci"
tar -xf "$validation_dir/image.tar" -C "$validation_dir/oci"
python3 -B scripts/validate-local.py "$validation_dir/oci"
```

The validator verifies corresponding sources, both policy groups, runtime SQL tests, and a common SQLite source ID across all four platforms. It imports a single-platform view with unchanged image and attestation digests, avoiding Scout's native-platform selection when inspecting a full local index. Reports are saved outside the repository. An optional `--scout /path/to/docker-scout` selects a task-local CLI version without replacing an installed plugin.

Rerun the final command against the same OCI directory when changing only policies. Use `--no-cache` on the build when a fresh SQLite source download is required; production deployment always uses fresh inputs.
