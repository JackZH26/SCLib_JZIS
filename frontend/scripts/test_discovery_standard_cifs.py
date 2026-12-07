"""Integrity and geometry tests using archived real structures and isolated fixtures."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("importer", Path(__file__).with_name("discovery-standard-cifs.py"))
importer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(importer)
ASSETS = Path(__file__).resolve().parents[1] / "public/discovery-research/structures"


class StandardPackageTests(unittest.TestCase):
    def test_missing_checksum_is_not_a_verified_package(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "Missing SHA256SUMS"):
                importer.verify_hashes(Path(temp))

    def test_hashes_bind_exact_bytes_and_reject_duplicate_or_external_entries(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            lines = []
            # These are integrity-only fixtures, never parsed as scientific CIFs.
            for name, *_ in importer.FILES:
                data = ("integrity fixture: " + name).encode()
                (root / name).write_bytes(data)
                lines.append(hashlib.sha256(data).hexdigest() + "  " + name)
            manifest = root / "SHA256SUMS.txt"
            manifest.write_text("\n".join(lines) + "\n")
            self.assertEqual(len(importer.verify_hashes(root)), 6)
            manifest.write_text("\n".join(lines + [lines[0]]) + "\n")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                importer.verify_hashes(root)
            manifest.write_text("\n".join(lines) + "\n")
            (root / importer.FILES[0][0]).write_bytes(b"changed fixture")
            with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                importer.verify_hashes(root)
            manifest.write_text("0" * 64 + "  ../external.cif\n")
            with self.assertRaisesRegex(ValueError, "basenames"):
                importer.verify_hashes(root)

    def test_real_na_cells_have_matching_periodic_structure(self):
        primitive, _ = importer.verify_structure(ASSETS / "NaMgAlO2B2_O3_Niggli_PBEPAW_T389.cif", "DC-002", 160, 7)
        conventional, _ = importer.verify_structure(ASSETS / "NaMgAlO2B2_O3_R3m_conv21_PBE_PAW_T389.cif", "DC-002", 160, 21)
        report = importer.check_equivalent_cells(primitive, conventional)
        self.assertEqual(report["primitive_atoms"], 7)
        self.assertAlmostEqual(report["conventional_to_primitive_volume_ratio"], 3, places=5)
        displaced = primitive.copy()
        displaced.positions[0, 0] += .15
        with self.assertRaises(ValueError):
            importer.check_equivalent_cells(displaced, conventional)

    def test_model_preserves_original_coordinates_and_periodic_images(self):
        path = ASSETS / "LiMgAlO2B2_S2_PBE.cif"
        atoms, symmetry = importer.verify_structure(path, "DC-001", 156, 7)
        data = importer.build_geometry(atoms, symmetry, path.name, hashlib.sha256(path.read_bytes()).hexdigest(), "DC-001")
        self.assertFalse(data["polar_axis"])
        for scene in data["scenes"].values():
            for instance in scene["atoms"]:
                site = data["atoms"][instance["base"]]
                self.assertEqual(instance["element"], site["element"])
                for axis in range(3):
                    self.assertAlmostEqual(instance["fractional"][axis], site["fractional"][axis] + instance["shift"][axis])
                    self.assertAlmostEqual(instance["xyz"][axis], sum(instance["fractional"][j] * data["cell_ang"][j][axis] for j in range(3)))
            self.assertTrue(scene["polyhedra"])


if __name__ == "__main__":
    unittest.main()
