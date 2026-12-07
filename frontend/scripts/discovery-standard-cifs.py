#!/usr/bin/env python3
"""Validate the seven-CIF standardized source package and stage viewer geometry, never run DFT.

Use the documented geometry environment (ASE, numpy, scipy, spglib).
The output is a review directory, not the public assets directory. Scientific
claims and candidate tiers must be reviewed separately before publication.
"""
import argparse
from collections import Counter
import hashlib
import itertools
import io
import json
from pathlib import Path
import re

import numpy as np
from ase.io import read
from ase.neighborlist import neighbor_list
from scipy.optimize import linear_sum_assignment
from scipy.spatial import ConvexHull, QhullError
import spglib

FILES = [
    ("DC-001_LiMgAlO2B2_S2_PBE_prim7.cif", "DC-001", 156, 7),
    ("DC-001_LiMgAlO2B2_S2_PBEsol_ONCV_prim7.cif", "DC-001", 156, 7),
    ("DC-002_NaMgAlO2B2_O3_PBE_PAW_conv21.cif", "DC-002", 160, 21),
    ("DC-002_NaMgAlO2B2_O3_PBEsol_ONCV_conv21.cif", "DC-002", 160, 21),
    ("DC-003_C1_3_Li3Al2O4B2C2_R3barM_PBE_prim.cif", "DC-003", 166, 13),
    ("DC-003_C1_3_Li3Al2O4B2C2_R3barM_PBE_conv_hex.cif", "DC-003", 166, 39),
    ("DC-002_NaMgAlO2B2_O3_PBEsol_ONCV_prim7.cif", "DC-002", 160, 7),
]
COMPOSITIONS = {
    "DC-001": {"Li": 1, "Mg": 1, "Al": 1, "O": 2, "B": 2},
    "DC-002": {"Na": 1, "Mg": 1, "Al": 1, "O": 2, "B": 2},
    "DC-003": {"Li": 3, "Al": 2, "O": 4, "B": 2, "C": 2},
}
LINK_CUTOFFS = {("Al", "O"): 2.35, ("B", "B"): 2.0, ("B", "C"): 2.0, ("C", "C"): 2.0}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_hashes(package, manifest_content=None):
    manifest = package / "SHA256SUMS.txt"
    require(manifest.is_file(), "Missing SHA256SUMS.txt; no source hashes have been verified")
    hashes, paths = {}, {}
    for line in (manifest.read_bytes() if manifest_content is None else manifest_content).decode("utf-8").splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([a-fA-F0-9]{64})\s+\*?(.+)", line)
        require(match is not None, "Invalid SHA256 manifest line")
        digest, name = match.groups()
        if name.startswith("./"):
            name = name[2:]
        relative = Path(name)
        require(not relative.is_absolute() and relative.parts in ((relative.name,), ("cifs", relative.name)) and relative.name not in (".", ".."), "Manifest entries must be basenames or cifs/basenames")
        require(relative.name not in hashes, f"Duplicate checksum entry: {name}")
        hashes[relative.name] = digest.lower()
        paths[relative.name] = relative
    verified = {}
    for name, *_ in FILES:
        require(name in hashes, f"Missing checksum for {name}")
        path = package / paths[name]
        require(path.is_file() and path.resolve().is_relative_to(package.resolve()), f"Missing or external CIF: {name}")
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        require(digest == hashes[name], f"SHA256 mismatch: {name}")
        verified[name] = (content, digest)
    return verified


def verify_structure(path, candidate, expected_group, expected_count, content=None):
    # Parse exactly the bytes whose digest was checked, not a second file read.
    data = path.read_bytes() if content is None else content
    atoms = read(io.BytesIO(data), format="cif")
    require(np.isfinite(atoms.cell.array).all() and atoms.get_volume() > 0, f"Invalid cell: {path.name}")
    require(np.isfinite(atoms.positions).all(), f"Non-finite positions: {path.name}")
    occupancy = atoms.info.get("occupancy", {})
    require(all(len(site) == 1 and all(abs(v - 1) < 1e-8 for v in site.values()) for site in occupancy.values()),
            f"Partial/mixed occupancies need a separate rendering review: {path.name}")
    counts = Counter(atoms.get_chemical_symbols())
    formula = COMPOSITIONS[candidate]
    require(set(counts) == set(formula), f"Unexpected elements: {path.name}")
    multiples = {counts[element] / count for element, count in formula.items()}
    require(len(multiples) == 1 and next(iter(multiples)).is_integer(), f"Wrong stoichiometry: {path.name}")
    require(expected_count is None or len(atoms) == expected_count, f"Unexpected cell atom count: {path.name}")
    cell = (atoms.cell.array, atoms.get_scaled_positions(), atoms.numbers)
    symmetry = spglib.get_symmetry_dataset(cell, symprec=1e-4)
    require(symmetry is not None and symmetry.number == expected_group,
            f"Symmetry differs from supplied designation: {path.name}; found {getattr(symmetry, 'number', None)}")
    return atoms, symmetry


def check_equivalent_cells(first, second):
    """Compare canonical primitive lattices and all sites, allowing origin shifts."""
    standardized = [spglib.standardize_cell((a.cell.array, a.get_scaled_positions(), a.numbers),
                    to_primitive=True, no_idealize=False, symprec=1e-4) for a in (first, second)]
    require(all(x is not None for x in standardized), "Primitive standardization failed")
    (a, p, species), (b, q, other) = standardized
    require(np.allclose(a, b, atol=1e-4, rtol=0), "Canonical primitive lattices differ")
    require(Counter(species) == Counter(other), "Primitive compositions differ")
    shifts = np.array(list(itertools.product((-1, 0, 1), repeat=3)))
    lattice_rotations = spglib.get_symmetry((a, [[0, 0, 0]], [1]), symprec=1e-4)["rotations"]
    max_error = None
    for rotation in lattice_rotations:
        if round(np.linalg.det(rotation)) != 1:
            continue
        rotated = q @ rotation.T
        for anchor in np.flatnonzero(other == species[0]):
            aligned = (rotated + p[0] - rotated[anchor]) % 1
            diff = (p[:, None, :] - aligned[None, :, :] + .5) % 1 - .5
            costs = np.linalg.norm((diff[:, :, None, :] + shifts) @ a, axis=-1).min(axis=-1)
            costs[species[:, None] != other[None, :]] = 1e6
            rows, cols = linear_sum_assignment(costs)
            error = float(costs[rows, cols].max())
            max_error = error if max_error is None else min(max_error, error)
    require(max_error is not None and max_error < 1e-3, "Primitive sites do not match after rigid rotation and origin shift")
    ratio = second.get_volume() / first.get_volume()
    require(abs(ratio - len(second) / len(first)) < 1e-5, "Cell volume and atom multiplicities disagree")
    return {"primitive_atoms": len(p), "conventional_to_primitive_volume_ratio": ratio, "max_site_error_ang": max_error}


def build_geometry(atoms, symmetry, name, digest, candidate):
    raw = atoms.get_scaled_positions()
    symbols = atoms.get_chemical_symbols()
    cell = atoms.cell.array
    i_list, j_list, offsets, distances = neighbor_list("ijSd", atoms, 2.7)
    neighbors = [[] for _ in atoms]
    for i, j, offset, distance in zip(i_list, j_list, offsets, distances):
        neighbors[int(i)].append({"atom": int(j), "element": symbols[j], "shift": offset.tolist(), "distance_ang": float(distance)})
    sites = [{"id": i, "element": element, "fractional": raw[i].tolist(), "display_fractional": raw[i].tolist(),
              "wyckoff": symmetry.wyckoffs[i], "neighbors": sorted(neighbors[i], key=lambda x: x["distance_ang"])}
             for i, element in enumerate(symbols)]
    scenes = {}
    for n in (1, 2):
        instances = {}

        def add(site, shift):
            key = (site, *shift)
            if key not in instances:
                frac = raw[site] + shift
                instances[key] = {"id": len(instances), "base": site, "element": symbols[site], "fractional": frac.tolist(),
                                  "xyz": (frac @ cell).tolist(), "shift": list(shift)}
            return instances[key]["id"]

        core = [(i, (x, y, 0)) for x, y in itertools.product(range(n), repeat=2) for i in range(len(atoms))]
        for site, shift in core:
            add(site, shift)
        bonds, polyhedra, seen_bonds = [], [], set()
        for site, shift in core:
            center = add(site, shift)
            oxygen_ids = []
            for neighbor in neighbors[site]:
                pair = tuple(sorted((symbols[site], neighbor["element"])))
                if neighbor["distance_ang"] >= LINK_CUTOFFS.get(pair, 0):
                    continue
                target_shift = tuple(int(a + b) for a, b in zip(shift, neighbor["shift"]))
                target = add(neighbor["atom"], target_shift)
                key = tuple(sorted((center, target)))
                if key not in seen_bonds:
                    bonds.append({"i": center, "j": target, "distance_ang": neighbor["distance_ang"]})
                    seen_bonds.add(key)
                if symbols[site] == "Al" and neighbor["element"] == "O":
                    oxygen_ids.append(target)
            if len(oxygen_ids) >= 4:
                coords = {a["id"]: a["xyz"] for a in instances.values()}
                try:
                    hull = ConvexHull([coords[j] for j in oxygen_ids])
                    polyhedra.append({"center": center, "vertices": oxygen_ids,
                                     "faces": [[oxygen_ids[int(j)] for j in face] for face in hull.simplices]})
                except QhullError:
                    pass  # Planar coordination has no 3D polyhedron.
        scenes[str(n)] = {"atoms": sorted(instances.values(), key=lambda a: a["id"]), "bonds": bonds,
                          "polyhedra": polyhedra, "repeats": [n, n, 1]}
    return {"candidate_id": candidate, "formula": atoms.get_chemical_formula(), "space_group": symmetry.international,
            "space_group_number": int(symmetry.number), "source": f"structures/{name}", "source_sha256": digest,
            "cell_ang": cell.tolist(), "atoms_in_display_cell": len(atoms), "origin_shift_fractional": [0, 0, 0],
            "network_bases": [i for i, s in enumerate(symbols) if s in ("B", "C")],
            "polar_axis": False, "atoms": sites, "scenes": scenes,
            "link_cutoffs_ang": {"-".join(k): v for k, v in LINK_CUTOFFS.items()},
            "interpretation": "Exact source CIF coordinates. Selected distance-based neighbor links and Al-O coordination hulls are illustrative; they are not bond-order, phonon-stability or superconductivity evidence. No polar axis is inferred by this importer."}


def stage_package(package, output):
    require(not output.exists(), "Output must be a new review directory; existing evidence is never overwritten")
    manifest_path = package / "SHA256SUMS.txt"
    require(manifest_path.is_file(), "Missing SHA256SUMS.txt; no source hashes have been verified")
    manifest_content = manifest_path.read_bytes()
    verified = verify_hashes(package, manifest_content)
    structures, models, records = {}, {}, []
    for name, candidate, group, count in FILES:
        atoms, symmetry = verify_structure(package / name, candidate, group, count, verified[name][0])
        structures[name] = atoms
        models[name] = build_geometry(atoms, symmetry, name, verified[name][1], candidate)
        records.append({"file": name, "sha256": verified[name][1], "candidate": candidate, "atoms": len(atoms),
                        "space_group": int(symmetry.number), "symmetry_tolerance_ang": 1e-4})
    equivalence = check_equivalent_cells(structures[FILES[4][0]], structures[FILES[5][0]])
    output.mkdir(parents=True)
    (output / "structures").mkdir()
    (output / "models").mkdir()
    for name, (content, _) in verified.items():
        (output / "structures" / name).write_bytes(content)
        (output / "models" / (Path(name).stem + ".json")).write_text(json.dumps(models[name], separators=(",", ":")) + "\n")
    # Keep the upstream manifest byte-for-byte, and create a separate manifest
    # for the staged flat download directory. Their paths intentionally differ.
    (output / "source-SHA256SUMS.txt").write_bytes(manifest_content)
    (output / "structures/SHA256SUMS.txt").write_text(''.join(f'{digest}  {name}\n' for name, (_, digest) in verified.items()))
    report = {"source_files": records, "dc003_cell_equivalence": equivalence, "DFT_executed": False,
              "scientific_claims_reviewed": False, "production_ready": False,
              "next": "Review geometry and numerical reports, bind candidate registry and asset manifest, run browser and release checks."}
    (output / "structure-verification.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(stage_package(args.package, args.output), indent=2))
