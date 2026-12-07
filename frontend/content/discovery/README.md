# Discovery research feature

`/discovery` is a server-rendered English research article. It replaces the old
public candidate/tool overview; its six retired subroutes permanently redirect
to the article. Research APIs, retained evidence and administrative functions
are not deleted. The shared website header, footer and documentation routes
remain the canonical navigation.

## Sources and scientific scope

- Li manuscript, figures and original MIT crystal renderer: repository
  `JackZH26/strong-bond-metallization-limgalo2b2`, commit
  `069d5e7c6563e427456e3b7c1594d7a5c6e37324`.
- Na-O3 CIFs and T389 numerical records: `JackZH26/al-o-superconductivity`, commit
  `36eb693216f49815bdf1ab0a9774aa93d654b765`. Only the selected structures and a
  derived numerical evidence record are included, not the private research log.
- Author preprint: <https://zenodo.org/records/24893810>. It covers Li-S2;
  the later Na-O3 evidence is attributed separately.
- `public/discovery-research/asset-manifest.json` records the asset hashes.

Tier-3 is an internal theoretical milestone, not synthesis or experimental
superconductivity. Hero temperatures use explicitly conditional isotropic
estimates. Na raw PBE Z (-6.95 cm^-1) and PBEsol interpolation (-31.2379 cm^-1)
negative frequencies remain disclosed. Neither all-zone phonon stability nor
oxygen-vacancy immunity is asserted. Finite-pool hull values and model/sampling
limitations remain visible. No DFT jobs were rerun for this website change.

## Editing and regeneration

Edit `scripts/discovery-editorial-build.py`, then run it with Python 3. It emits
the trusted static HTML in `article.ts`; request parameters and API output must
never enter that HTML. Styles are scoped to `.discovery-feature` and geometry,
figures and PDFs are served locally, including when a preview base path is set.

The small `ResearchEnhancer` client leaf mounts interaction listeners after
loading local geometry. It aborts requests, disconnects observers, removes event
listeners, cancels drawing frames and revokes download URLs on navigation.

`scripts/discovery-crystal-geometry.py` uses ASE, NumPy, SciPy and spglib
(validated with ASE 3.26.0 and spglib 2.7.0). It adapts the Li rendering data
format to the actual Na Niggli seven-atom primitive CIF and conventional
21-atom ABC-stacked CIF. spglib identifies R3m (160) with a 1e-4 Å tolerance;
the expanded CIF serialization itself uses P1. Fractional coordinates and full
cell matrices are retained. Origin shifts are display-only; periodic neighbors
complete the AlO6 polyhedra and B-B network. The primitive c vector is tilted
and must not be replaced by the conventional hexagonal axis.

Regenerated geometry must be reviewed before updating the frozen manifest.
Keep CIF/source hashes and source commits when changing data. The experimental
validation field remains null until independently evidenced.

## Verification and release

- `node --test tests/discovery-editorial.test.mjs`: file integrity, real Na
  periodic geometry, coordination, honest evidence and downloadable links.
- `pnpm exec vitest run tests/component/design-navigation.test.tsx`: independent
  server article, website/documentation navigation and removed byline.
- `pnpm exec playwright test tests/e2e/discovery-stream.spec.ts tests/e2e/discovery-source-candidates.spec.ts --workers=1`:
  production-mode desktop/mobile interactions, keyboard tabs, primitive/ABC
  switching, figure dialogs, cleanup after navigation and legacy redirects.
- Run the repository's required CI and signed-image release procedure. The
  normal public API and Search/Ask availability gates, backup/rollback checks
  and deployment acceptance still apply to this frontend feature.

Removing the feature byline does not remove the author's paper credit,
scientific citations, preprint link or source license.

## Three-candidate source update, 7 December 2026

The candidate registry binds seven verified structures from
`JackZH26/al-o-superconductivity` commit
`38768c588e947fb5059ca3d7c9d6364588cda433`. The ZIP preserves all upstream CIF
bytes and the upstream manifest directory layout. Individual downloads have a
separate flat SHA256 manifest. Older asset URLs remain available.

`python scripts/discovery-standard-cifs.py PACKAGE NEW_REVIEW_DIRECTORY`
requires ASE, numpy, scipy and spglib. It verifies checksums, compositions and
symmetry and compares the DC-003 primitive/conventional cells. The seven files
include the six requested structures and the additional Na PBEsol primitive
cell. DC-003 contains 13/39 atoms with equivalent periodic coordinates. The
renderer uses distance-based links and explicitly leaves its centrosymmetric
structure without a polar-axis label.

`python scripts/discovery-dc003-figure.py` requires matplotlib and regenerates
the figure from `sources/dc003-evidence.json`. Teal (#2C9CA0) marks sampled
positive frequencies, navy (#1F4E79) the in-plane interpolation, and red
(#D9291C) the unresolved negative 3D minimum. The temperature comparison uses
navy circles and coral (#D77A7E) dashed squares, so color is not the only cue.

Scientific reconciliation:
- DC-003 is project V2, not a third legacy Tier-3 milestone.
- PBE Allen-Dynes: 39.86-47.13 K at mu*=0.13/0.10, broadening 0.015 Ry.
- The separate MgB2-calibrated two-band Matsubara model reports 62.29-65.84 K
  at mu*=0.12/0.10, r=2.09. This is not measured or parameter-free.
- The 0.010 Ry 75.85-81.68 K range uses an earlier r=2.72 model; it is not
  convergence evidence for the r=2.09 result.
- Raw 3D interpolation retains 47 modes below -5 cm^-1, minimum -69.7715.
  The positive +15.8714 minimum belongs only to in-plane interpolation.
- CIF/JSON a=2.767955 and conventional c=49.085477 A are used; conflicting
  README table values are disclosed. No calculation has been rerun here.
- Li manuscript interpretations and the prior Na phonon limitations remain
  visible. Neither a finite-pool hull nor lattice matching proves synthesis.

Validation includes the asset/geometry source tests, CIF integrity/equivalence
tests, navigation component tests and production-mode Discovery browser tests
for desktop/mobile, all variants, keyboard navigation, failure isolation and
legacy redirects. Publication also requires the normal CI, signed image,
backup/rollback and live SLO checks; passing frontend tests alone is insufficient.
