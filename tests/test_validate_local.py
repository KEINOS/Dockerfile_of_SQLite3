import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("validate_local", Path(__file__).resolve().parents[1] / "scripts/validate-local.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PlatformViewTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "blobs/sha256").mkdir(parents=True)

    def blob(self, document, media="application/vnd.oci.image.manifest.v1+json"):
        data = json.dumps(document).encode()
        checksum = hashlib.sha256(data).hexdigest()
        (self.root / "blobs/sha256" / checksum).write_bytes(data)
        return {"digest": "sha256:" + checksum, "size": len(data), "mediaType": media}

    def image(self, architecture):
        config = self.blob({"os": "linux", "architecture": architecture})
        return self.blob({"config": config, "layers": []})

    def test_selected_image_and_attestations_keep_their_original_digests(self):
        amd = self.image("amd64")
        arm = self.image("arm64")
        attestation = self.image("unknown")
        attestation["annotations"] = {"vnd.docker.reference.digest": amd["digest"]}
        nested = self.blob({"manifests": [arm, amd, attestation]}, "application/vnd.oci.image.index.v1+json")
        result = module.platform_index(self.root, {"manifests": [nested]}, "linux/amd64")
        self.assertEqual(result["manifests"], [amd, attestation])
        self.assertNotIn(arm, result["manifests"])

    def test_missing_platform_has_no_view(self):
        result = module.platform_index(self.root, {"manifests": [self.image("arm64")]}, "linux/amd64")
        self.assertIsNone(result)

    def test_corrupted_config_is_rejected_before_import(self):
        image = self.image("amd64")
        payload = json.loads(module.extractor.blob(self.root, image).read_text())
        config = self.root / "blobs/sha256" / payload["config"]["digest"].split(":")[1]
        config.write_text("corrupted")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            module.platform_index(self.root, {"manifests": [image]}, "linux/amd64")
