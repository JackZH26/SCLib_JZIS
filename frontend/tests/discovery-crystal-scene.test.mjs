import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createCrystalScene } from '../components/discovery/editorial/crystal-scene.js';

// Explicit synthetic rendering fixture, not a candidate geometry or calculation.
const synthetic = {
  cell_ang: [[4, 0, 0], [0, 4, 0], [0, 0, 4]], network_bases: [0, 1], polar_axis: false,
  scenes: {1: {atoms: [
    {id: 0, base: 0, element: 'C', xyz: [0, 0, 0]},
    {id: 1, base: 1, element: 'B', xyz: [1, 1, 0]},
  ], bonds: [{i: 0, j: 1}], polyhedra: []}},
};

test('carbon network renderer accepts C sites without adding a polar-axis claim', () => {
  const scene = createCrystalScene(synthetic);
  const svg = scene.interactiveSVG(640, 480, {n: 1, az: -35, el: 16});
  assert.match(svg, /C site 1/);
  assert.match(svg, /B site 2/);
  assert.doesNotMatch(svg, /polar|NaN|undefined/);
  const filtered = scene.view({x: 0, y: 0, w: 640, h: 480}, {n: 1, az: -35, el: 16, boronOnly: true});
  assert.equal(filtered.atoms.length, 2);
});

test('polar labels require an explicit reviewed flag, including for archived geometry', () => {
  const data = JSON.parse(readFileSync(new URL('../public/discovery-research/models/na-geometry.json', import.meta.url)));
  const options = {n: 1, az: -35, el: 16};
  assert.doesNotMatch(createCrystalScene(data).interactiveSVG(640, 480, options), />polar</);
  assert.match(createCrystalScene({...data, polar_axis: true}).interactiveSVG(640, 480, options), />polar</);
});

test('an empty network filter remains finite and does not fabricate atoms', () => {
  const result = createCrystalScene({...synthetic, network_bases: []})
    .view({x: 0, y: 0, w: 640, h: 480}, {n: 1, boronOnly: true});
  assert.equal(result.atoms.length, 0);
  assert.equal(result.svg, '');
});
