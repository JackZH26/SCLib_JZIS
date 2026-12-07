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

## Three-candidate update in development

The DC-001 / DC-002 / DC-003 registry is in `candidates.json`. Candidate identity,
scientific headline, structure variants and rendering annotations are separate.
The two existing candidates retain their archived source geometries and their
calculation caveats. DC-003 has no geometry or numerical claims until its source
package and research report are received and reviewed. This draft is not ready
for production publication; a passing UI test does not close that data gap.

`python scripts/discovery-standard-cifs.py PACKAGE NEW_REVIEW_DIRECTORY` verifies
all six designated CIFs against the supplied `SHA256SUMS.txt`, checks composition
and symmetry, compares the DC-003 primitive/conventional structures, and stages
byte-identical CIFs plus derived geometry. Parsing uses the verified bytes.
The symmetry designation is a checked expectation, not inferred from the filename.
All graph links are distance-based illustration, with explicit cutoffs; the
importer does not assert bond order, superconductivity or a polar direction.

After reviewing the staged structures and latest numerical reports, bind the
actual model/CIF variants in `candidates.json`, replace the DC-003 pending text,
update the original/derived hashes in the frozen asset manifest, and add the
standard package download. Do not replace missing results with estimated values.
Retain archived filenames for existing incoming links. Review the source scope
of the Li preprint separately from later DC-002 and DC-003 reports.

Local checks for this extension:
- `node --test tests/discovery-editorial.test.mjs tests/discovery-crystal-scene.test.mjs`
- `python scripts/test_discovery_standard_cifs.py` in the geometry environment
- `pnpm exec vitest run tests/component/design-navigation.test.tsx`
- Existing Discovery Playwright tests, extended for the third tab, variant binding,
  failed geometry, keyboard navigation and client-navigation cleanup.
