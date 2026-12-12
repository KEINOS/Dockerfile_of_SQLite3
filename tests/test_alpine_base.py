import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from alpine_base import digests


class PlatformDigestTest(unittest.TestCase):
    def setUp(self):
        self.index = {"mediaType": "application/vnd.oci.image.index.v1+json", "digest": "sha256:" + "0" * 64,
                      "manifests": [{"digest": "sha256:" + str(n) * 64,
                                     "platform": dict(os="linux", architecture=arch, **extra)}
                                    for n, arch, extra in [(1, "amd64", {}), (2, "arm64", {"variant": "v8"}),
                                                           (3, "arm", {"variant": "v7"}), (4, "arm", {"variant": "v6"})]]}

    def test_each_platform_gets_its_own_child_and_shared_index(self):
        for n, platform in enumerate(["linux/amd64", "linux/arm64", "linux/arm/v7", "linux/arm/v6"], 1):
            self.assertEqual(digests(self.index, platform), ["0" * 64, str(n) * 64])

    def test_child_manifest_is_not_accepted_as_an_index(self):
        self.index["mediaType"] = "application/vnd.oci.image.manifest.v1+json"
        with self.assertRaisesRegex(ValueError, "multi-platform"):
            digests(self.index, "linux/amd64")

    def test_missing_platform_rejected(self):
        with self.assertRaisesRegex(ValueError, "one Alpine"):
            digests(self.index, "linux/s390x")

    def test_duplicate_platform_rejected(self):
        self.index["manifests"].append(self.index["manifests"][0])
        with self.assertRaisesRegex(ValueError, "one Alpine"):
            digests(self.index, "linux/amd64")

    def test_invalid_digest_rejected(self):
        self.index["digest"] = "sha256:bad"
        with self.assertRaisesRegex(ValueError, "Invalid"):
            digests(self.index, "linux/amd64")
