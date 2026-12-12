import hashlib
import importlib.util
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("extract_licensing", Path(__file__).resolve().parents[1] / "scripts/extract-licensing.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class OCIExtractionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "blobs/sha256").mkdir(parents=True)

    def blob(self, data):
        digest = hashlib.sha256(data).hexdigest()
        (self.root / "blobs/sha256" / digest).write_bytes(data)
        return {"digest": "sha256:" + digest}

    def image(self, filename="usr/share/sqlite3/licensing/packages.json", link=False):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tf:
            member = tarfile.TarInfo(filename)
            if link:
                member.type = tarfile.SYMTYPE
                member.linkname = "/outside"
            else:
                member.size = 2
            tf.addfile(member, None if link else io.BytesIO(b"{}"))
        layer = self.blob(buffer.getvalue())
        config = self.blob(json.dumps({"os": "linux", "architecture": "amd64"}).encode())
        manifest = self.blob(json.dumps({"config": config, "layers": [layer]}).encode())
        index = self.blob(json.dumps({"manifests": [manifest]}).encode())
        (self.root / "index.json").write_text(json.dumps({"manifests": [index]}))
        return layer

    def test_extract_actual_layer_through_nested_index(self):
        self.image()
        module.extract(self.root, "linux/amd64", self.root / "out")
        self.assertEqual((self.root / "out/packages.json").read_text(), "{}")

    def test_different_platform_rejected(self):
        self.image()
        with self.assertRaisesRegex(ValueError, "found 0"):
            module.extract(self.root, "linux/arm64", self.root / "out")

    def test_corrupt_layer_rejected(self):
        layer = self.image()
        (self.root / "blobs/sha256" / layer["digest"].split(":")[1]).write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            module.extract(self.root, "linux/amd64", self.root / "out")

    def test_path_traversal_rejected(self):
        self.image("usr/share/sqlite3/licensing/../../outside")
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            module.extract(self.root, "linux/amd64", self.root / "out")

    def test_link_rejected(self):
        self.image(link=True)
        with self.assertRaisesRegex(ValueError, "Links"):
            module.extract(self.root, "linux/amd64", self.root / "out")
