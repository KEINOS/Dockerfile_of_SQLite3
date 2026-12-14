import hashlib
import importlib.util
import json
import tempfile
import subprocess
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("scout_policy", Path(__file__).resolve().parents[1] / "scripts/scout-policy.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SourceGateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "licenses").mkdir()
        (self.root / "licenses/GPL-2.0-only.txt").write_text("license fixture")
        (self.root / "busybox.src.tar.gz").write_bytes(b"source fixture")
        (self.root / "alpine-release.txt").write_text("3.25.0\n")
        (self.root / "sqlite.tar.gz").write_bytes(b"sqlite source fixture")
        self.manifest = {"sqlite_sha256": hashlib.sha256(b"sqlite source fixture").hexdigest(), "packages": [{"name": "busybox-binsh", "origin": "busybox", "version": "1.38.0-r9", "arch": "x86_64", "license": "GPL-2.0-only", "source": "busybox.src.tar.gz"}], "static_link_inputs": [], "sources": {"busybox.src.tar.gz": hashlib.sha256(b"source fixture").hexdigest()}}
        self.index = {"mediaType": "application/vnd.oci.image.index.v1+json", "digest": "sha256:" + "0" * 64,
                      "manifests": [{"digest": "sha256:" + str(n) * 64,
                                     "platform": dict(os="linux", architecture=arch, **extra)}
                                    for n, arch, extra in [(1, "amd64", {}), (2, "arm64", {"variant": "v8"}),
                                                           (3, "arm", {"variant": "v7"}), (4, "arm", {"variant": "v6"})]]}
        self.write_manifest()

    def write_manifest(self):
        (self.root / "packages.json").write_text(json.dumps(self.manifest))

    def test_exact_exception_and_latest_only(self):
        result = module.policy(self.root, "linux/amd64", self.index, "3.25.0")["policies"]
        self.assertEqual(set(result[0]["config"]["ignored_packages"]), {
            "pkg:apk/alpine/busybox-binsh@1.38.0-r9?arch=x86_64&distro=alpine-3.25.0&upstream=busybox",
            "pkg:apk/alpine/busybox-binsh@1.38.0-r9?os_name=alpine&os_version=3.25",
            "pkg:apk/alpine/busybox@1.38.0-r9?os_name=alpine&os_version=3.25"})
        self.assertEqual(result[1]["config"]["allowed_base_images"], ["docker.io/library/alpine:latest"])
        self.assertTrue(result[1]["config"]["allowed_distros_only"])
        self.assertEqual(result[1]["config"]["allowed_distros"], [{"name": "alpine", "version": "3.25"}])

    def test_new_version_of_approved_combination_is_accepted(self):
        self.manifest["packages"][0]["version"] = "99.0-r0"
        self.write_manifest()
        module.policy(self.root, "linux/amd64", self.index, "3.25.0")

    def test_new_package_origin_and_license_each_require_review(self):
        for field, value in [("name", "new-package"), ("origin", "unreviewed-origin"),
                             ("license", "GPL-3.0-only"), ("license", "Unknown-License")]:
            with self.subTest(field=field, value=value):
                original = self.manifest["packages"][0][field]
                self.manifest["packages"][0][field] = value
                self.write_manifest()
                with self.assertRaisesRegex(ValueError, "Unapproved package"):
                    module.policy(self.root, "linux/amd64", self.index, "3.25.0")
                self.manifest["packages"][0][field] = original

    def test_candidate_cannot_approve_its_own_distribution(self):
        with self.assertRaisesRegex(ValueError, "does not match official"):
            module.policy(self.root, "linux/amd64", self.index, "3.26.0")

    def test_wrong_architecture_rejected(self):
        self.manifest["packages"][0]["arch"] = "aarch64"
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "architecture mismatch"):
            module.policy(self.root, "linux/amd64", self.index, "3.25.0")

    def test_tampered_source_rejected(self):
        (self.root / "busybox.src.tar.gz").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            module.policy(self.root, "linux/amd64", self.index, "3.25.0")

    def test_uncovered_package_rejected(self):
        self.manifest["packages"][0]["source"] = "missing.src.tar.gz"
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "Missing sources"):
            module.policy(self.root, "linux/amd64", self.index, "3.25.0")

    def test_missing_license_rejected(self):
        (self.root / "licenses/GPL-2.0-only.txt").unlink()
        with self.assertRaisesRegex(ValueError, "Missing license"):
            module.policy(self.root, "linux/amd64", self.index, "3.25.0")

    def test_traversal_rejected(self):
        self.manifest["sources"] = {"../outside.src.tar.gz": "ignored"}
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "Invalid source"):
            module.policy(self.root, "linux/amd64", self.index, "3.25.0")

    def test_sqlite_source_tampering_rejected(self):
        (self.root / "sqlite.tar.gz").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "SQLite source checksum"):
            module.policy(self.root, "linux/amd64", self.index, "3.25.0")


class SmokeAssertionTest(unittest.TestCase):
    def test_equality_rejects_different_values(self):
        script = (Path(__file__).resolve().parents[1] / "run-test.sh").read_text()
        function = script.split("AssertEqual() {", 1)[1].split("\n}", 1)[0]
        command = "AssertEqual() {" + function + "\n}\nAssertEqual expected different"
        result = subprocess.run(["sh", "-c", command], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Expect: expected", result.stderr)
