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

`scripts/scout-policy.py` checks the embedded source archive hashes and license texts before generating exact version-, architecture-, and distribution-specific package exceptions. Uncovered packages remain subject to Scout's default copyleft policy. Source collection fails the build when a recipe, source checksum, or license text cannot be obtained.

The approved-base policy permits only `docker.io/library/alpine:latest`. Its fixed distribution-version allowlist is disabled intentionally: validating new Alpine releases is the purpose of this image. Other policies, including base freshness, attestations, non-root execution, and vulnerability checks, remain enabled. The SBOM scan is retained.

The same generated policy must be supplied to Scout in pull requests and deployment. Running Scout without it evaluates Docker's generic defaults, which prohibit copyleft packages and may lag newly released Alpine versions.
