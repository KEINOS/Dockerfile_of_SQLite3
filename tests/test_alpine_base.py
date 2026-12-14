import io
import tarfile
import sys
from unittest.mock import patch
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from alpine_base import digests, current_release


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


class OfficialReleaseTest(unittest.TestCase):
    setUp = PlatformDigestTest.setUp

    def test_release_is_read_from_correct_official_child_without_running_it(self):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            item = tarfile.TarInfo("alpine-release")
            value = b"3.25.0\n"
            item.size = len(value)
            archive.addfile(item, io.BytesIO(value))
        with patch("alpine_base.subprocess.check_output", side_effect=["owned-container\n", stream.getvalue()]) as output:
            with patch("alpine_base.subprocess.run") as cleanup:
                self.assertEqual(current_release(self.index, "linux/arm/v6"), "3.25.0")
        command = output.call_args_list[0].args[0]
        self.assertEqual(command[1], "create")
        self.assertIn("linux/arm/v6", command)
        self.assertEqual(command[-1], "docker.io/library/alpine@sha256:" + "4" * 64)
        cleanup.assert_called_once()
        self.assertEqual(cleanup.call_args.args[0], ["docker", "rm", "owned-container"])

    def test_cleanup_even_when_release_archive_is_invalid(self):
        with patch("alpine_base.subprocess.check_output", side_effect=["owned-container\n", b"not a tar"]):
            with patch("alpine_base.subprocess.run") as cleanup:
                with self.assertRaises(tarfile.ReadError):
                    current_release(self.index, "linux/amd64")
                cleanup.assert_called_once()
