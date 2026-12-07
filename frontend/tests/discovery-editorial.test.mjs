import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { createHash } from "node:crypto";
import path from "node:path";
const frontend = path.resolve(import.meta.dirname, "..");
const assets = path.join(frontend, "public/discovery-research");
const read = name => readFileSync(path.join(assets, name), "utf8");
const geometry = name => JSON.parse(read(`models/${name}.json`));
const sha = value => createHash("sha256").update(value).digest("hex");

test("published research assets match their frozen manifest", () => {
  for (const file of JSON.parse(read("asset-manifest.json")).files) {
    assert.equal(sha(readFileSync(path.join(assets, file.path))), file.sha256, file.path);
  }
});

test("Na viewer uses actual seven/21 atom CIFs, preserving periodic geometry", () => {
  for (const [name, count] of [["na-geometry", 7], ["na-conventional-geometry", 21]]) {
    const g = geometry(name);
    assert.equal(g.atoms.length, count);
    assert.equal(g.space_group_number, 160);
    assert.equal(g.source_sha256, sha(readFileSync(path.join(assets, g.source))));
    assert.equal(g.atoms.filter(a => a.element === "Na").length, count / 7);
    assert.equal(g.atoms.filter(a => a.element === "Li").length, 0);
    for (const scene of Object.values(g.scenes)) for (const a of scene.atoms) {
      const base = g.atoms[a.base];
      assert.equal(a.element, base.element);
      for (let i = 0; i < 3; i++) {
        assert.ok(Math.abs(a.fractional[i] - base.display_fractional[i] - a.shift[i]) < 1e-8);
        const xyz = a.fractional.reduce((sum, f, j) => sum + f * g.cell_ang[j][i], 0);
        assert.ok(Math.abs(xyz - a.xyz[i]) < 1e-8);
      }
    }
    assert.ok(Math.abs(g.bond_lengths_ang.B_B - 1.733927) < 1e-5);
    for (const a of g.atoms.filter(a => a.element === "Al")) assert.equal(a.neighbors.filter(n => n.element === "O").length, 6);
  }
});

test("the new English article retains negative/unknown evidence and all local links", () => {
  const source = readFileSync(path.join(frontend, "content/discovery/article.ts"), "utf8");
  const article = JSON.parse(source.slice(source.indexOf(" = ") + 3).trim().replace(/;$/, ""));
  assert.doesNotMatch(article, /class="byline"|O3 structure pending|Principal Investigator|<script|\p{Script=Han}/u);
  for (const text of ["−31.24", "not experimentally", "24893810", "25.4-32.7", "+180.27", "not rigorous lower bounds"]) {
    // The exact synthesis disclaimer uses 'not been experimentally'.
    assert.ok(article.includes(text === "not experimentally" ? "not been experimentally" : text), text);
  }
  for (const match of article.matchAll(/(?:href|src|data-figure)="\/discovery-research\/([^"#]+)"/g)) {
    assert.ok(existsSync(path.join(assets, match[1])), match[1]);
  }
  const record = JSON.parse(read("sources/na-o3-evidence.json"));
  assert.equal(record.experimental_validation, null);
  assert.equal(record.phonon_interpolation.min_freq_cm1, -31.2379);
});
