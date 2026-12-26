import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from headronist import registry


class RegistryTests(unittest.TestCase):
    def test_fingerprint_includes_registry_metadata(self):
        data = registry.load()
        changed = copy.deepcopy(data)
        changed["status"][next(iter(changed["status"]))] = "changed"
        self.assertNotEqual(registry.fingerprint(data)["digest"], registry.fingerprint(changed)["digest"])

    def test_cache_detects_same_size_and_timestamp_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            path.write_text('{"value":"old"}')
            with patch.object(registry, "REGISTRY", path):
                self.assertEqual(registry.load()["value"], "old")
                stamp = path.stat()
                path.write_text('{"value":"new"}')
                os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                self.assertEqual(registry.load()["value"], "new")

    def test_references(self):
        self.assertEqual(registry.check(registry.load()), [])

    def test_alias(self):
        data = registry.load()
        self.assertEqual(registry.resolve("website", data)[0], "web")

    def test_reject_unknown(self):
        with self.assertRaises(ValueError):
            registry.resolve("nonexistent", registry.load())

    def test_fingerprint_is_stable(self):
        data = registry.load()
        self.assertEqual(registry.fingerprint(data), registry.fingerprint(data))

    def test_no_remote_dependencies(self):
        self.assertTrue(registry.load()["policy"]["offline"])
        self.assertFalse(registry.load()["policy"]["externalRuntimeDependencies"])

    def test_compatibility(self):
        self.assertEqual(registry.load()["compatibility"]["baseline"], ["v10", "v11", "v12", "v13"])


if __name__ == "__main__":
    unittest.main()
