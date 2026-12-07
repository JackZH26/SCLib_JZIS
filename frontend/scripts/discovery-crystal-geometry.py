#!/usr/bin/env python3
"""Adapt the pinned Li viewer's geometry pipeline to actual T389 Na-O3 CIFs.

Regeneration: Python with ase, numpy, scipy and spglib. No DFT is rerun.
The expanded P1 CIF encoding is preserved; symmetry is checked separately.
"""
from pathlib import Path
import hashlib
import itertools
import json
import numpy as np
from ase.io import read
from scipy.spatial import ConvexHull
import spglib

ROOT = Path(__file__).resolve().parents[1] / 'public/discovery-research'


def build(filename, name, shift_z):
    source = ROOT / 'structures' / filename
    at = read(source)
    cell, raw, syms = at.cell.array, at.get_scaled_positions(), at.get_chemical_symbols()
    symmetry = spglib.get_symmetry_dataset((cell, raw, at.numbers), symprec=1e-4)
    assert symmetry.number == 160, (filename, symmetry.number)
    primitive = spglib.find_primitive((cell, raw, at.numbers), symprec=1e-4)
    assert len(primitive[1]) == 7
    shifted = raw.copy()
    shifted[:, 2] = (shifted[:, 2] + shift_z) % 1
    atoms = [dict(id=i, element=el, fractional=raw[i].tolist(),
                  display_fractional=shifted[i].tolist(), wyckoff=symmetry.wyckoffs[i])
             for i, el in enumerate(syms)]
    for i, a in enumerate(atoms):
        a['neighbors'] = []
        for j, b in enumerate(atoms):
            for shift in itertools.product(range(-1, 2), repeat=3):
                dist = float(np.linalg.norm((raw[j] + shift - raw[i]) @ cell))
                if .1 < dist < 2.65:
                    a['neighbors'].append(dict(atom=j, element=b['element'], shift=list(shift), distance_ang=dist))
        a['neighbors'].sort(key=lambda b: b['distance_ang'])
    al = next(a for a in atoms if a['element'] == 'Al')
    boron = next(a for a in atoms if a['element'] == 'B')
    ao = [b['distance_ang'] for b in al['neighbors'] if b['element'] == 'O']
    bb = [b['distance_ang'] for b in boron['neighbors'] if b['element'] == 'B']
    assert len(ao) == 6 and len(bb) == 3
    scenes = {}
    for n in (1, 2):
        instances = {}

        def add(i, shift):
            key = (i, *shift)
            if key not in instances:
                fr = shifted[i] + np.array(shift)
                instances[key] = dict(id=len(instances), base=i, element=syms[i],
                                      fractional=fr.tolist(), xyz=(fr @ cell).tolist(), shift=list(shift))
            return instances[key]['id']

        core = [(i, (ix, iy, 0)) for ix, iy in itertools.product(range(n), repeat=2) for i in range(len(at))]
        for i, s in core:
            add(i, s)
        polys = []
        for i, s in core:
            if syms[i] not in ('Al', 'B'):
                continue
            neighbors = []
            for j, el in enumerate(syms):
                if (syms[i] == 'Al' and el != 'O') or (syms[i] == 'B' and el != 'B'):
                    continue
                cutoff = 2.2 if syms[i] == 'Al' else 1.85
                for ds in itertools.product(range(-1, 2), repeat=3):
                    shift = tuple(s[k] + ds[k] for k in range(3))
                    d = np.linalg.norm((shifted[j] + shift - shifted[i] - s) @ cell)
                    if .1 < d < cutoff:
                        neighbors.append(add(j, shift))
            assert len(neighbors) == (6 if syms[i] == 'Al' else 3)
            if syms[i] == 'Al':
                by_id = {a['id']: a for a in instances.values()}
                faces = [[neighbors[int(j)] for j in face] for face in ConvexHull([by_id[k]['xyz'] for k in neighbors]).simplices]
                polys.append(dict(center=add(i, s), vertices=neighbors, faces=faces))
        aa = sorted(instances.values(), key=lambda a: a['id'])
        bonds = []
        for i, a in enumerate(aa):
            for b in aa[i+1:]:
                d = float(np.linalg.norm(np.array(a['xyz']) - b['xyz']))
                pair = sorted([a['element'], b['element']])
                if (pair == ['B', 'B'] and .1 < d < 1.85) or (pair == ['Al', 'O'] and .1 < d < 2.2):
                    bonds.append(dict(i=a['id'], j=b['id'], distance_ang=d))
        scenes[str(n)] = dict(atoms=aa, bonds=bonds, polyhedra=polys, repeats=[n, n, 1])
    boron_z = min(shifted[i, 2] for i, el in enumerate(syms) if el == 'B')
    data = dict(formula='NaMgAlO2B2-O3', space_group='R3m', space_group_number=160,
                source='structures/' + filename, source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                source_commit='36eb693216f49815bdf1ab0a9774aa93d654b765',
                cell_ang=cell.tolist(), a_ang=float(at.cell.lengths()[0]), c_ang=float(at.cell.lengths()[2]),
                atoms_per_primitive_cell=7, atoms_in_display_cell=len(at),
                boron_layer_z=float(boron_z), boron_layer_bases=[i for i,el in enumerate(syms) if el=='B' and abs(shifted[i,2]-boron_z)<.01],
                origin_shift_fractional=[0, 0, shift_z], atoms=atoms, scenes=scenes,
                bond_lengths_ang=dict(B_B=float(np.mean(bb)), Al_O_short=min(ao), Al_O_long=max(ao)),
                interpretation='Actual relaxed PBE-PAW coordinates. P1 is the expanded CIF encoding; spglib identifies R3m at 1e-4 Angstrom tolerance. Radii are illustrative; only selected nearest-neighbor links are shown. A display-only origin shift does not change the archived CIF. The polar direction is normal to the basal plane; it is not the tilted c vector of the Niggli cell or a measured polarization.')
    (ROOT / 'models' / name).write_text(json.dumps(data, separators=(',', ':')) + '\n')
    return dict(file=filename, sha256=data['source_sha256'], symmetry=symmetry.international,
                atoms=len(at), primitive_atoms=7, volume_ang3=at.get_volume(), bond_lengths_ang=data['bond_lengths_ang'])


if __name__ == '__main__':
    results = [build('NaMgAlO2B2_O3_Niggli_PBEPAW_T389.cif', 'na-geometry.json', .20),
               build('NaMgAlO2B2_O3_R3m_conv21_PBE_PAW_T389.cif', 'na-conventional-geometry.json', .08)]
    assert abs(results[1]['volume_ang3'] / results[0]['volume_ang3'] - 3) < 1e-6
    for key in results[0]['bond_lengths_ang']:
        assert abs(results[0]['bond_lengths_ang'][key] - results[1]['bond_lengths_ang'][key]) < 1e-5
    print(json.dumps(results, indent=2))
