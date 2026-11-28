"""PIN-1 (tsp-hqm1p.182.948.1): the gpu-um toolchain recipe identity is a
platform.lock field. PIN-4 (tsp-hqm1p.182.948.4) consumed the one-shot
lock-mirror migration that re-keyed the image mirror onto it.

Design: runs/pin-chain-mechanical-design-20261127.md D1 layer 1-2 and PIN-1/PIN-4.
- platform.lock has exactly one [[producer_recipes]] row, gpu-um-toolchain,
  naming gpu-um-tsp docker/Dockerfile.ge8300-mesa-cross by content sha256.
- core/profile.py load_lock refuses a lock whose row is missing, has an
  extra key, or has a sha256 that is not 64 lowercase hex.
- ci/lock-mirrors.toml keys mirror image-gpu-um-toolchain-source directly on
  the recipe field and the PF_GPU_UM_TOOLCHAIN_RECIPE_SHA256 ARG, with no
  mirror_migrations left; the manifest parses.
"""
import importlib.util
import pathlib
import re
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("pf_profile_recipes", ROOT / "core/profile.py")
profile = importlib.util.module_from_spec(spec)
spec.loader.exec_module(profile)
sys.path.insert(0, str(ROOT / "ci"))
import check_lock_mirrors as gate  # noqa: E402

LOCK = ROOT / "platform.lock"
MANIFEST = ROOT / "ci" / "lock-mirrors.toml"
ROW_KEYS = {"name", "repo", "path", "sha256"}
WANT_ROW = {
    "name": "gpu-um-toolchain",
    "repo": "gpu-um-tsp",
    "path": "docker/Dockerfile.ge8300-mesa-cross",
}
# sha256 of docker/Dockerfile.ge8300-mesa-cross at gpu-um-tsp 874354c9 and
# dfdb19f1 (unchanged since 11-19).
RECIPE_SHA256 = "d92f04dd59ec602bd3b29e90da5fa01f28b97a5c42e4c639fe76d8b990a86663"


def _rows(text):
    return tomllib.loads(text).get("producer_recipes")


def _load_lock_text(text):
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "platform.lock"
        path.write_text(text)
        with mock.patch.object(profile, "LOCK", str(path)):
            return profile.load_lock()


def _replace_row(text, new_row):
    """The lock text with its one [[producer_recipes]] table replaced."""
    m = re.search(r"(?ms)^\[\[producer_recipes\]\]\n.*?(?=^\[|\Z)", text)
    if not m:
        raise AssertionError("platform.lock has no [[producer_recipes]] table")
    return text[:m.start()] + new_row + text[m.end():]


class ProducerRecipeLockField(unittest.TestCase):
    def test_lock_has_exactly_the_gpu_um_toolchain_row(self):
        rows = _rows(LOCK.read_text())
        self.assertIsInstance(rows, list, "platform.lock needs [[producer_recipes]]")
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        self.assertEqual(set(row), ROW_KEYS)
        self.assertEqual({k: row[k] for k in WANT_ROW}, WANT_ROW)
        self.assertEqual(row["sha256"], RECIPE_SHA256)

    def test_load_lock_accepts_the_real_lock(self):
        profile.load_lock()

    def test_load_lock_refuses_a_missing_row(self):
        text = _replace_row(LOCK.read_text(), "")
        with self.assertRaises(profile.ProfileSchemaError):
            _load_lock_text(text)

    def test_load_lock_refuses_an_extra_key(self):
        text = LOCK.read_text()
        row = (
            "[[producer_recipes]]\n"
            'name = "gpu-um-toolchain"\n'
            'repo = "gpu-um-tsp"\n'
            'path = "docker/Dockerfile.ge8300-mesa-cross"\n'
            f'sha256 = "{RECIPE_SHA256}"\n'
            'commit = "0123456789abcdef0123456789abcdef01234567"\n\n'
        )
        with self.assertRaises(profile.ProfileSchemaError):
            _load_lock_text(_replace_row(text, row))

    def test_load_lock_refuses_a_bad_sha256(self):
        text = LOCK.read_text()
        for bad in ("d92f04dd", RECIPE_SHA256.upper(), RECIPE_SHA256[:-1] + "g"):
            row = (
                "[[producer_recipes]]\n"
                'name = "gpu-um-toolchain"\n'
                'repo = "gpu-um-tsp"\n'
                'path = "docker/Dockerfile.ge8300-mesa-cross"\n'
                f'sha256 = "{bad}"\n\n'
            )
            with self.subTest(sha256=bad), self.assertRaises(profile.ProfileSchemaError):
                _load_lock_text(_replace_row(text, row))


class GpuUmToolchainRecipeMirror(unittest.TestCase):
    def test_manifest_keys_the_mirror_on_the_recipe_field(self):
        data = tomllib.loads(MANIFEST.read_text())
        self.assertEqual(data.get("mirror_migrations", []), [])
        found = [m for m in data["mirrors"] if m.get("id") == "image-gpu-um-toolchain-source"]
        self.assertEqual(len(found), 1, "one image-gpu-um-toolchain-source mirror")
        mirror = found[0]
        self.assertEqual(mirror["platform_field"], "producer_recipes.gpu-um-toolchain.sha256")
        self.assertEqual(mirror["consumer_path"], "build/Dockerfile.pf")
        self.assertEqual(mirror["template"], "ARG PF_GPU_UM_TOOLCHAIN_RECIPE_SHA256={value}")
        self.assertEqual(mirror["expected_matches"], 1)

    def test_manifest_parses_without_a_migration(self):
        manifest = gate.parse_manifest(MANIFEST.read_bytes())
        self.assertEqual(manifest.mirror_migrations, ())


if __name__ == "__main__":
    unittest.main()
