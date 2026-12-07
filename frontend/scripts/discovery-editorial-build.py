"""Build the approved Discovery research feature from version-pinned local assets."""
from pathlib import Path
from html import escape
import json
import re
import xml.etree.ElementTree as ET

FRONTEND = Path(__file__).resolve().parents[1]
ROOT = FRONTEND / "public/discovery-research"
MANIFEST = {'preprint_pdf': 'assets/papers/Zhou_From_Strong_Bond_Metallization_To_LiMgAlO2B2_Mechanistic_Large_Language_Model_And_Lightweight_DFT_Co_Design_Of_Polar_Aluminum_Oxyboride_Superconductor_Candidates_2026.pdf', 'preprint_supplement': 'assets/papers/Zhou_From_Strong_Bond_Metallization_To_LiMgAlO2B2_Mechanistic_Large_Language_Model_And_Lightweight_DFT_Co_Design_Of_Polar_Aluminum_Oxyboride_Superconductor_Candidates_Supplementary_Information_2026.pdf'}
REPO = "https://github.com/JackZH26/strong-bond-metallization-limgalo2b2"
PIN = REPO + "/blob/069d5e7c6563e427456e3b7c1594d7a5c6e37324/"
LI = '<span class="formula">LiMgAlO<sub>2</sub>B<sub>2</sub></span>'
NA = '<span class="formula">NaMgAlO<sub>2</sub>B<sub>2</sub></span>'
LI2 = '<span class="formula">Li<sub>2</sub>AlO<sub>2</sub>B<sub>2</sub></span>'
MG = '<span class="formula">MgB<sub>2</sub></span>'

CANDIDATES = json.loads((FRONTEND / "content/discovery/candidates.json").read_text())["candidates"]
def chemical_formula(value):
    return '<span class="formula">' + re.sub(r'(\d+(?:\.\d+)?)', r'<sub>\1</sub>', escape(value)) + '</span>'
tabs = ''.join(
    f'<button class="material-tab" id="tab-{escape(c["tab"])}" role="tab" aria-selected="{str(i == 0).lower()}" '
    f'aria-controls="crystal-panel" tabindex="{0 if i == 0 else -1}" data-material="{escape(c["tab"])}">'
    f'<span class="tab-formula">{escape(c["id"])}</span><small>{chemical_formula(c["formula"])}</small></button>'
    for i, c in enumerate(CANDIDATES)
)

def figure(file, number, title, caption, alt, takeaway="", extra=""):
    path = f"assets/figures/{file}.svg"
    _, _, width, height = ET.parse(ROOT / path.removeprefix("assets/")).getroot().attrib["viewBox"].split()
    label = f"Figure {number}. {title}"
    return f'''<figure class="paper-figure" id="figure-{number}">
      <div class="figure-image"><button class="figure-open" type="button" data-figure="{path}" data-title="{escape(label)}" aria-label="Enlarge {escape(label)}">
        <img src="{path}" width="{width}" height="{height}" alt="{escape(alt)}" loading="lazy" decoding="async"></button></div>
      <div class="figure-toolbar"><span>Calculated results / manuscript {file.split('_')[0].replace('Fig', 'Fig. ')}</span><button type="button" data-figure="{path}" data-title="{escape(label)}">View larger ↗</button></div>
      <figcaption><strong>{label}.</strong> {caption} <a href="{PIN}figures/v11/{file}.svg" target="_blank" rel="noopener">Source</a></figcaption>
      {f'<p class="figure-takeaway">{takeaway}</p>' if takeaway else ''}{extra}</figure>'''

figures = {
    "workflow": figure("Fig1_workflow", "1", "A mechanism-constrained discovery loop",
        "Physical hypotheses are tested with DFT and DFPT, then retained, revised or falsified. The frozen 765-job ledger covers the manuscript discovery stages on one M4 Pro Mac mini. Revision runs and later project milestones are outside this count. Different models and execution harnesses changed together, so the timing comparison is not a controlled model benchmark.",
        "Physical principle, mechanistic proposal, DFT and DFPT tests, and evidence decision, above archived job, wall-time and CPU-core-hour comparisons."),
    "structure": figure("Fig2_structure", "2", "A boron honeycomb beside an aluminum-oxygen spacer",
        "The relaxed PBE-SSSP Li-S2 structure is shown as a 2 × 2 × 1 periodic view, with a seven-atom primitive-cell outline. Al has six nearest oxygen neighbors. The displayed fractional z origin is shifted by +0.20; CIF coordinates and distances are unchanged. The c axis indicates polar symmetry, not measured ferroelectric polarization.",
        "Li-S2 ball-and-stick structure, boron layer top view and reciprocal-space path. Boron sheets sit between Li, Mg and Al-O layers."),
    "electronic": figure("Fig3_electronic", "3", "Metallic states in the strong-bond network",
        "PBE-SSSP electronic bands and Löwdin orbital-projected DOS. Energies are referenced to the Fermi level of the 18 × 18 × 8 calculation. DOS uses 0.12 eV Gaussian broadening and both-spin normalization. The in-plane B p orbitals contribute 55.9% of total DOS at the Fermi level under this convention.",
        "Electronic bands cross the Fermi energy, alongside total and orbital-resolved density of states with strong boron p-x and p-y contributions.",
        "The evidence supports metallic boron-derived states next to the Al-O spacer; it does not establish pairing inside Al-O bonds."),
    "fermi": figure("Fig4_fermi_surfaces", "4", "Related to MgB₂, but electronically distinct",
        "Li-S2 bands 12, 13 and 14 form A-centered pockets, a Γ-A cylinder and K-H sheets. The MgB₂ reference retains two Γ-A cylinders. Surfaces come from archived eigenvalue meshes with equal Cartesian reciprocal-axis scales. Colors identify band indices, not orbital purity or gap size.",
        "Six calculated Fermi surfaces compare three Li-S2 sheets with three MgB2 sheets. Li-S2 includes A-centered pockets and one continuous central cylinder.",
        extra='<div class="actions"><a class="button secondary" href="assets/models/Fermi_surfaces_v11.html" target="_blank">Explore in 3D ↗</a><span class="pairing-note">Archived interactive model / opens in a new tab</span></div>'),
    "phonon": figure("Fig5_phonon_epc", "5", "Phonons and electron-phonon coupling",
        "PBE 3 × 3 × 2 dynamical matrices, crystal acoustic sum rule, 9 × 9 × 4 Sternheimer SCF and 18 × 18 × 8 EPC sampling. Markers retain the softer B-B modes found in denser direct checks. At electronic broadening 0.015 Ry, native spectral integration gives λ = 0.7644, while direct star-weighted summation gives λ = 0.8021. Neither curve is rescaled to hide this difference.",
        "Harmonic phonon dispersion, atom-projected phonon density of states, Eliashberg spectral function and cumulative coupling. Direct checks show optical-mode sampling sensitivity."),
    "pairing": figure("Fig6_pairing", "6", "A conditional pairing scale",
        "Isotropic Allen-Dynes estimates use the calculated spectral moments and the stated Coulomb pseudopotential μ*. PBE gives 42.3 K at μ* = 0.10 and 34.0 K at μ* = 0.13; PBEsol gives 38.9 K and 30.7 K. The measured 39 K MgB₂ reference is not a transferable correction factor.",
        "Calculated transition temperature decreases with increasing Coulomb pseudopotential. PBE, PBEsol and MgB2 calculations are distinguished from the experimental MgB2 reference.",
        "These values are conditional harmonic estimates, not experimental transitions or rigorous lower bounds."),
    "stability": figure("Fig7_stability", "7", "Metastability remains a central constraint",
        "Finite-reference-pool distances, matched pressure response and neutral-defect energetics. Li-S2 lies +134.13 meV/atom above its finite-pool hull; missing competing phases can increase that distance within the same energy model. The NaMg entry in this manuscript figure is the S2 structure, not the later O3 milestone.",
        "Finite-pool hull distances, increasing decomposition enthalpy with pressure, and oxygen-vacancy and antisite formation energies. The sodium comparison is Na-S2.",
        "A positive phonon result does not establish thermodynamic stability or a viable synthesis route."),
    "negative": figure("FigS6_li2_phonon", "S1", "A negative control that changes the conclusion",
        "For Li₂AlO₂B₂-S2, coarse-grid interpolation conceals a direct PBE M-point instability of −257.8 cm⁻¹. An apparently attractive pairing calculation cannot establish equilibrium superconductivity for this unstable structure.",
        "Li2-S2 phonon interpolation with a directly calculated negative M-point mode below zero."),
    "broadening": figure("FigS7_broadening", "S2", "Electronic broadening is consequential",
        "The archived coupling and isotropic estimates vary strongly with electronic broadening on the sampled q grids. Joint k/q/broadening convergence remains an open test.",
        "Electron-phonon coupling and calculated transition temperature change substantially with electronic broadening."),
    "independent": figure("FigS8_independent_phonon", "S3", "An independent PBEsol check",
        "The archived PBEsol-ONCVPSP check uses a 3 × 3 × 1 q grid, with a direct A-point marker. This independent method and its sampling are reported separately from the PBE 3 × 3 × 2 calculation.",
        "PBEsol harmonic phonon dispersion, phonon density of states and coupling spectrum for Li-S2."),
    "fingerprints": figure("FigS11_fingerprints", "S4", "Calculated experimental discriminants",
        "Simulated Cu Kα powder diffraction and calculated Γ optical-mode markers help distinguish Li-S2 from MgB₂ impurities. Mode markers are not measured Raman spectra or predicted Raman intensities.",
        "Simulated diffraction peaks and calculated optical-mode positions distinguish the proposed Li-S2 structure from MgB2."),
}

chapters = [
    ("design", "Design principle"), ("method", "Discovery method"),
    ("electrons", "Electronic evidence"), ("pairing", "Phonons & pairing"),
    ("sodium", "The Na-O3 milestone"), ("carbon", "The C1_3 candidate"), ("stability", "Stability & experiment"),
    ("progress", "Research progress"), ("resources", "Paper & data"),
]
nav = "".join(f'<a href="#{key}">{title}</a>' for key, title in chapters)

page = '''<section class="hero" aria-labelledby="page-title">
  <div class="hero-copy">
    <p class="eyebrow">SCLib Discovery</p>
    <h1 id="page-title">Strong-bond metallization</h1>
    <p class="hero-deck">Three candidates. One design principle. Evidence that can be tested.</p>
    <div class="material-info" id="material-info" aria-live="polite" aria-atomic="true">
      <span class="milestone-label" id="milestone-label">DC-001 / project V3, legacy Tier-3</span>
      <h2 id="material-formula">@@LI@@</h2>
      <p class="material-subtitle" id="material-subtitle">P3m1 (No. 156) / 7 atoms per primitive cell</p>
      <div class="pairing-scale"><strong id="pairing-value">34.0-42.3</strong><span id="pairing-unit">K</span></div>
      <p class="pairing-note" id="pairing-label">Conditional isotropic Allen-Dynes estimate<br>PBE at μ* = 0.13 and 0.10, respectively</p>
      <div class="actions"><a href="#electrons" class="button" id="evidence-link">Read the evidence <span aria-hidden="true">↓</span></a><a class="text-link" href="assets/structures/LiMgAlO2B2_S2_PBE.cif" download id="cif-link">Download CIF ↗</a></div>
    </div>
  </div>
  <div class="viewer-wrap">
    <div class="material-tabs" role="tablist" aria-label="Discovery candidate crystal structures">@@TABS@@</div>
    <label class="structure-variant-control" id="structure-variant-control" hidden>Display structure<select id="structure-variant" aria-label="Display structure"></select></label>
    <div id="crystal-panel" class="viewer-panel" role="tabpanel" aria-labelledby="tab-li">
      <div class="viewer-legend" id="element-legend" aria-label="Atom colors"></div>
      <div id="crystal-stage" tabindex="0" role="group" aria-label="Interactive Li-S2 crystal. Drag to rotate. Use arrow keys to rotate and plus or minus to zoom." aria-describedby="model-hint">
        <noscript><img src="assets/figures/Fig2_structure.svg" alt="Static Li-S2 crystal structure"></noscript>
      </div>
      <div class="viewer-controls" aria-label="Crystal view controls">
        <button type="button" data-view="oblique" aria-pressed="true">Layered 3D</button>
        <button type="button" data-view="side" aria-pressed="false">Side view</button>
        <button type="button" data-view="boron" aria-pressed="false">B layer</button>
        <span class="control-divider" aria-hidden="true"></span>
        <button type="button" id="zoom-out" aria-label="Zoom out">−</button>
        <button type="button" id="zoom-in" aria-label="Zoom in">+</button>
        <button type="button" id="reset-view">Reset</button>
      </div>
      <button type="button" class="small-button touch-toggle" id="touch-toggle" aria-pressed="false">Enable touch rotation</button>
      <p class="viewer-hint" id="model-hint">Drag to rotate. Select an atom to inspect its archived coordinates.</p>
    </div>
    <details class="structure-details" id="structure-details"><summary>Structure & rendering details</summary><div class="structure-detail-body">
      <p id="cell-description">PBE-SSSP: a = b = 2.98306 Å; c = 8.54075 Å. This 2 × 2 × 1 view includes periodic neighbors; the primitive cell contains 7 independent atoms. Solid outline: primitive cell. Dashed outline: repeated cell.</p>
      <p id="rendering-description">Six O neighbors complete each Al coordination polyhedron. Only selected B-B and Al-O nearest-neighbor links are drawn. Atomic radii are illustrative. The display-only z shift is +0.20; archived coordinates are unchanged.</p>
      <div class="detail-controls"><button class="small-button" type="button" id="toggle-cell" aria-pressed="true">Cell boundaries</button><button class="small-button" type="button" id="toggle-poly" aria-pressed="true">AlO₆ polyhedra</button><button class="small-button" type="button" id="toggle-labels" aria-pressed="false">Atom labels</button><button class="small-button" type="button" id="toggle-repeat" aria-pressed="true">2 × 2 × 1</button><button class="small-button" type="button" id="export-svg">Export view SVG</button></div>
    </div></details>
    <aside class="atom-inspector" id="atom-inspector" hidden aria-label="Selected atom"><button class="small-button close-atom" id="close-atom" type="button">Close</button><h3 id="atom-title"></h3><div id="atom-content"></div></aside>
  </div>
</section>
<div class="preview-note"><p>Theoretical candidates. Synthesis and superconductivity have not been experimentally verified. V2 and V3 denote project evidence grades, not experimental verification.</p><a href="https://zenodo.org/records/24893810" target="_blank" rel="noopener">Read the preprint ↗</a></div>
<section class="abstract" aria-labelledby="abstract-title">
  <div class="abstract-content"><h2 id="abstract-title">A testable route from strong bonds to pairing</h2>
    <p>Can a light-element covalent network remain metallic beside an aluminum-oxygen layer? The current register identifies DC-001 (Li-S2), DC-002 (Na-O3), and the newly registered DC-003 (C1_3). DC-003 extends the architecture to a B-C network beside a lithium-aluminum-oxygen block. Its source CIFs and calculation records are now available, with unresolved three-dimensional phonon behavior. The Li study brings together crystal structures, electronic states, phonons and competing-phase tests. Its central result is a specific architecture that can be reproduced and challenged, with a conditional pairing scale and unresolved synthesis constraints.</p>
    <p class="preprint-line"><a href="https://zenodo.org/records/24893810" target="_blank" rel="noopener">Author preprint on Zenodo</a> / not peer reviewed.<br>The preprint covers DC-001 (Li-S2). DC-002 (Na-O3) and DC-003 (C1_3) are separate project records.</p>
  </div>
</section>
<details class="chapter-nav-mobile"><summary>On this page</summary><nav aria-label="Article chapters, mobile">@@NAV@@</nav></details>
<div class="article-layout"><aside class="chapter-nav" aria-label="Article chapters"><p>In this research</p>@@NAV@@<a class="nav-resource" href="@@PREPRINTPDF@@" target="_blank">Download preprint PDF ↗</a></aside>
<article>
<section class="article-section" id="design" aria-labelledby="design-title"><h2 id="design-title">Put strong-bond electrons<br>at the Fermi level.</h2>
  <div class="prose"><p>The design principle is strong-bond electron metallization: bring electrons associated with strong covalent bonding into low-energy metallic states while preserving the lattice. @@MG@@ provides a useful reference through its boron network and bond-stretching electron-phonon coupling.</p>
  <p>Aluminum-oxygen materials pose an additional challenge. Their bonding states often sit inside an insulating framework. The research therefore distinguishes two mechanisms rather than treating aluminum content alone as evidence of superconductivity.</p></div>
  <div class="method-routes"><div><h3>Carriers within Al-O</h3><p>Test whether an Al-O or oxynitride network can directly sustain mobile low-energy carriers and a material-specific pairing mechanism.</p><span>Exploratory route A</span></div><div><h3>An Al-O unit beside an active layer</h3><p>Use the aluminum-containing unit to change charge transfer and geometry around a metallic covalent network, then test its role against matched controls.</p><span>Li-S2 follows route B</span></div></div>
  @@FIG_STRUCTURE@@
  <div class="prose"><p>In Li-S2, asymmetric Li and Mg layers flank the boron honeycomb beside a six-coordinate Al-O spacer. Al/Ga substitution controls show a composition-specific electronic response. They support an active role for the spacer, while leaving steric and orbital contributions incompletely separated.</p></div>
</section>
<section class="article-section" id="method" aria-labelledby="method-title"><h2 id="method-title">Propose. Calculate. Try to falsify.</h2>
  <div class="prose"><p>Every proposal begins with a reconstructible crystal, a mechanistic role for aluminum, the strongest competing explanation and a calculation capable of distinguishing them. Language models assist hypothesis formulation and script preparation. Deterministic Quantum ESPRESSO calculations supply the numerical evidence.</p>
  <p>The workflow separates a numerical failure from a physical instability. Relaxation, matched substitutions, direct zone-boundary phonons and competing-phase calculations feed back into the next proposal. Originality is checked independently; absence of a precedent in a search is not proof of worldwide priority.</p></div>
  @@FIG_WORKFLOW@@
  <details class="source-disclosure"><summary>How do project evidence grades work?</summary><div><p>The 7 December register uses chronological DC identifiers and separate verification grades. DC-001 and DC-002 are labeled V3-CrossChecked; DC-003 is labeled V2-FullBZ-Matsubara. These are reported project labels. The numerical limitations on this page remain part of their interpretation. Under the earlier scientific contract, Tier-1 requires structural retention and low-energy electronic-state evidence. Tier-2 adds same-structure pairing-mechanism and temperature-scale evidence. Tier-3 adds independent cross-method checks, quantitative competing-explanation tests and an experimental discrimination protocol. These are internal theoretical milestones. Physical synthesis and superconductivity still require independent experimental confirmation.</p><p><a href="assets/sources/SCIENTIFIC_CONTRACT.md" target="_blank">Read the archived scientific contract ↗</a></p></div></details>
</section>
<section class="article-section" id="electrons" aria-labelledby="electrons-title"><h2 id="electrons-title">The Li-S2 electronic baseline</h2>
  <div class="prose"><p>@@LI@@-S2 adopts the polar trigonal space group P3m1, with seven atoms per primitive cell. Independent PBE and PBEsol relaxations retain the layer arrangement. Full-path bands and orbital-projected DOS establish a multi-sheet metal with substantial in-plane boron character near the Fermi level.</p></div>
  @@FIG_ELECTRONIC@@
  <div class="prose"><h3>Why the Fermi surface matters</h3><p>Broken horizontal mirror symmetry permits hybridization near the Fermi level. One branch forms closed A-centered pockets, alongside a continuous Γ-A cylinder and K-H sheets. This topology differs from the two central cylinders of @@MG@@, so an inherited MgB₂ two-gap correction is not justified.</p></div>
  @@FIG_FERMI@@
</section>
<section class="article-section" id="pairing" aria-labelledby="pairing-title"><h2 id="pairing-title">Pairing evidence, with its conditions</h2>
  <div class="prose"><p>The sampled Li-S2 harmonic calculations support dynamical stability: the reported PBE path and dense interpolation have no imaginary modes, and direct M/A checks under both functionals are positive. This is evidence for the tested structures and sampling, not a proof of stability at all temperatures or under arbitrary disorder.</p></div>
  @@FIG_PHONON@@
  <div class="result-pair" aria-label="PBE direct-star spectral moments"><div><strong>0.8021</strong><span>Electron-phonon coupling λ<br>Direct star-weighted PBE sum</span></div><div><strong>860.2 K</strong><span>Logarithmic phonon frequency<br>At electronic broadening 0.015 Ry</span></div></div>
  <div class="prose"><p>The small boron-derived Fermi surface makes k-point sampling and electronic broadening consequential. Denser direct checks soften the B-B optical mode substantially. Fine k/q sampling and joint convergence are needed before interpreting a narrow temperature range as a robust forecast.</p></div>
  @@FIG_PAIRING@@
  <div class="reading-note"><strong>How the interpretation changed.</strong> The latest project register lists a 41.1-55.9 K calibrated two-band range for DC-001. This preserves the project's historical interpretation. In the audited v1.1 manuscript, the two-band construction is a constrained sensitivity exercise. The primary numbers above are conditional isotropic estimates; they are not rigorous lower bounds.</div>
  <details class="source-disclosure"><summary>Inspect the independent method and broadening sensitivity</summary><div>@@FIG_INDEPENDENT@@@@FIG_BROADENING@@</div></details>
</section>
<section class="article-section" id="sodium" aria-labelledby="sodium-title"><h2 id="sodium-title">A second milestone: Na-O3</h2>
  <div class="prose"><p>The project update dated 4 December 2026 identifies @@NA@@-O3, R3m (No. 160), as a second Tier-3 milestone. It reports that a unimodular Niggli reduction resolved FFT distortion associated with a sharply rhombohedral primitive cell, allowing the structure to be reassessed.</p>
  <p>This is a useful methodological distinction: changing the cell basis should preserve the physical structure. A numerical pathology must be diagnosed before it is interpreted as a material instability.</p></div>
  <div class="na-research"><h3>From the archived T389 calculations</h3><p>The T389 numerical audit is retained, and the viewer now uses the standardized CIF package at research commit 38768c5. PBE-PAW and PBEsol-ONCV conventional cells contain 21 atoms; a seven-atom PBEsol primitive option is also available. The file hashes, compositions and R3m symmetry were checked for this update.</p>
    <dl class="na-findings"><div><dt>Conditional isotropic estimate</dt><dd>25.4-32.7 K</dd><small>PBEsol-ONCV; μ* = 0.13 and 0.10; q = 3 × 3 × 1, dense k = 12 × 12 × 4; broadening 0.015 Ry.</small></div><div><dt>Na/Mg exchange energy</dt><dd>+0.754 eV</dd><small>Reported PBE-SSSP, 28-atom supercell; one antisite pair. Favorable ordering in this tested configuration.</small></div><div><dt>TiB₂(0001) mismatch</dt><dd>+0.90%</dd><small>Geometric match to a = 3.030 Å; strain cost +0.952 meV/atom. Interface stability and synthesis remain untested.</small></div><div><dt>Finite-pool hull distance</dt><dd>+180.27 meV/atom</dd><small>42-phase reference pool at ambient pressure. This phase is metastable within the sampled energy model.</small></div></dl>
  </div>
  <div class="prose"><h3>Numerical diagnosis is part of the evidence</h3><p>The original PBE Z-point calculation included a small negative mode (−6.95 cm⁻¹). Basis reduction, acoustic-sum-rule treatment and frozen-phonon checks support the sampled O3 modes. However, the archived PBEsol 24 × 24 × 8 interpolation retains four modes below −5 cm⁻¹, with a minimum of −31.24 cm⁻¹. A converged, all-zone positive spectrum is not established by these records. The Na-S2 shear instability remains in the record; it is not an O3 result.</p><p>At 0.015 Ry broadening, the archived O3 coupling is λ = 0.7270 and ω<sub>log</sub> = 827.6 K. Increasing broadening to 0.020 Ry reduces the isotropic temperature range to 16.1-22.2 K. The earlier 32-46 K project interpretation depends on calibration assumptions; it is not an independently established transition temperature or a rigorous bound.</p></div>
  <div class="reading-note">The reported oxygen-vacancy energies are positive at the sampled O-rich and Mg/MgO limits; the lower value at the Mg/MgO O-poor reference is +0.677 eV. This does not establish immunity to oxygen loss, charged defects or disorder. <a href="assets/sources/na-o3-evidence.json" target="_blank">Inspect the conditions and source record ↗</a>.</div>
</section>
<section class="article-section" id="carbon" aria-labelledby="carbon-title"><h2 id="carbon-title">DC-003: a covalent B-C bilayer</h2>
  <div class="prose"><p><span class="formula">Li<sub>3</sub>Al<sub>2</sub>O<sub>4</sub>B<sub>2</sub>C<sub>2</sub></span> (C1_3) extends the design to a heteronuclear boron-carbon network beside a lithium-aluminum-oxygen block. The checksum-verified PBE structure has centrosymmetric R-3m symmetry (No. 166), 13 atoms in the primitive cell and 39 in the conventional hexagonal cell. These are equivalent representations of one relaxed structure, not independent calculations.</p>
  <p>The archived geometry has a = 2.7680 Å and a conventional c = 49.0855 Å, with in-plane B-C distances of about 1.599 Å. In the matched Al-to-Ga substitution, a increases to 2.8299 Å and the reported bond-stretching deformation potential falls from 17.614 to 16.558 eV/Å. This supports a composition-specific role for the aluminum-containing block; it does not isolate all contributions to pairing.</p></div>
  <div class="na-research"><h3>Calculated scales, with their assumptions</h3><dl class="na-findings">
    <div><dt>Conditional isotropic estimate</dt><dd>39.9-47.1 K</dd><small>Allen-Dynes; PBE, μ* = 0.13 and 0.10, electronic broadening 0.015 Ry. λ = 0.9762; ω<sub>log</sub> = 654.25 K.</small></div>
    <div><dt>Calibrated two-band model</dt><dd>62.3-65.8 K</dd><small>Matsubara solution; μ* = 0.12 and 0.10; σ = 0.015 Ry. MgB₂ = 39 K calibration, anisotropy ratio 2.09 and σ-state fraction 0.4275. At μ* = 0.13: 60.66 K.</small></div>
    <div><dt>Finite-pool hull distance</dt><dd>+139.06 meV/atom</dd><small>Ambient-pressure, 51-phase reference pool. The structure remains metastable in this energy model.</small></div>
    <div><dt>Proposed LiBC(0001) match</dt><dd>0.779%</dd><small>Reported lattice mismatch. A geometric screening result, not a demonstrated growth interface or synthesis route.</small></div>
  </dl></div>
  <div class="prose"><h3>Positive sampled modes; unresolved three-dimensional interpolation</h3><p>Direct Γ, M, K and ZA checks have positive reported optical or finite-q minima. All five irreducible points of the 3 × 3 × 1 grid are positive after the stated acoustic treatment. The non-Γ minimum of the in-plane interpolation is +15.87 cm⁻¹. However, the raw three-dimensional interpolation contains 47 modes below −5 cm⁻¹, with a minimum of −69.77 cm⁻¹. These are out-of-plane interpolations from a grid with only one q<sub>z</sub> plane. Dense out-of-plane calculations are needed to distinguish interpolation error from a physical instability.</p>
  <p>The raw direct Γ record also retains a −7.10 cm⁻¹ translational mode before acoustic-sum-rule treatment. Positive optical modes and corrected acoustic zeros are reported separately. A converged, all-zone positive spectrum is not established by these records.</p></div>
  <figure class="paper-figure" id="figure-D1"><div class="figure-image"><button class="figure-open" type="button" data-figure="assets/figures/DC003_evidence.svg" data-title="Figure D1. DC-003 phonon and pairing checks" aria-label="Enlarge DC-003 phonon and pairing checks"><img src="assets/figures/DC003_evidence.svg" width="792" height="316.8" alt="DC-003 sampled phonon minima are positive, while raw 3D interpolation reaches minus 69.77 inverse centimeters. Isotropic pairing estimates decrease strongly with electronic broadening." loading="lazy"></button></div><div class="figure-toolbar"><span>T393 calculation record / PBE</span><button type="button" data-figure="assets/figures/DC003_evidence.svg" data-title="Figure D1. DC-003 phonon and pairing checks">View larger ↗</button></div><figcaption><strong>Figure D1. Sampling and model choices remain consequential.</strong> Left: selected direct checks and two distinct interpolation protocols; these points are not a phonon dispersion. Right: archived Allen-Dynes estimates across electronic broadening on the 3 × 3 × 1 q grid. The dotted line marks 0.015 Ry. No fitted curve or uncertainty interval is implied. <a href="assets/sources/dc003-evidence.json" target="_blank">Data and conditions ↗</a>.</figcaption></figure>
  <div class="prose"><h3>What the higher temperature range means</h3><p>The calibrated two-band result is a model-dependent pairing scale, not a measured transition or a parameter-free anisotropic calculation. The reported 75.85-81.68 K range at 0.010 Ry comes from an earlier r = 2.72 construction; it cannot be treated as a convergence check of the r = 2.09 Matsubara result. Independent PBEsol, anharmonic, defect and interface checks remain open. DC-003 is reported at project V2, not a third Tier-3 milestone.</p></div>
  <details class="source-disclosure"><summary>Structure provenance and source discrepancies</summary><div><p>The viewer follows the distributed CIF and numerical JSON, whose lattice parameters agree. The repository README table instead gives a = 2.8380 Å and c = 47.0641 Å for DC-003; those values are not used here. CIF files explicitly enumerate all sites in P1; symmetry analysis of the actual coordinates recovers R-3m at 10⁻⁴ Å tolerance. The 13-to-39 atom conversion preserves the periodic structure and triples the cell volume.</p><p><a href="assets/sources/structure-verification.json" target="_blank">Structure verification ↗</a> · <a href="https://github.com/JackZH26/al-o-superconductivity/blob/38768c588e947fb5059ca3d7c9d6364588cda433/evidence/t393-corridor2-3/t393_corridor2_3_results.json" target="_blank" rel="noopener">Pinned calculation record ↗</a></p></div></details>
</section>
<section class="article-section" id="stability" aria-labelledby="stability-title"><h2 id="stability-title">From a calculated phase<br>to an experimental test</h2>
  <div class="prose"><p>The largest barrier is thermodynamic. Li-S2 lies +134.13 meV/atom above the hull formed by the documented finite reference pool. Compression raises the decomposition enthalpy within the matched pressure set. These results motivate investigation of kinetic thin-film routes rather than a claim of an established equilibrium synthesis.</p></div>
  @@FIG_STABILITY@@
  <div class="prose"><h3>Ordering and compensation remain open</h3><p>Neutral oxygen vacancies can compensate the metallic carriers. Some Li/Mg and Li/Al antisite configurations are energetically favorable. A periodic 50/50 Li/Mg exchange cell retains about 90.5% of the matched ordered DOS, but its Γ phonon calculation was incomplete at the wall-time limit. Metallic DOS alone cannot establish a stable disordered superconductor.</p>
  <p>A convincing experiment must identify the intended structure, distinguish it from parasitic @@MG@@ and combine transport with magnetic evidence. Simulated diffraction and calculated optical-mode markers provide discriminants; they are not observations of a synthesized sample.</p></div>
  <details class="source-disclosure"><summary>View the calculated diffraction and optical-mode fingerprints</summary><div>@@FIG_FINGERPRINTS@@</div></details>
</section>
<section class="article-section" id="progress" aria-labelledby="progress-title"><h2 id="progress-title">What has been established,<br>and what comes next</h2>
  <div class="prose"><p>The current candidate register uses three stable identifiers. DC numbers identify candidates; they do not rank evidence. Historical candidates and counterexamples remain separate from the active list. The project's next target is a conditional 100 K or higher ambient-pressure scale; none of these three candidates has reached that target, and none is experimentally confirmed.</p></div>
  <div class="table-scroller" tabindex="0" role="region" aria-label="Candidate evidence table; scroll horizontally on narrow screens"><table class="research-table"><caption>Three registered candidates as of 7 December 2026. Project labels are attributed; numerical limitations are retained.</caption><thead><tr><th scope="col">Candidate</th><th scope="col">Project milestone</th><th scope="col">Available evidence</th></tr></thead><tbody>
    <tr><td class="material-cell">DC-001<br>@@LI@@<small>S2 / P3m1</small></td><td>V3-CrossChecked<small>Legacy Tier-3 / 3 Dec 2026</small></td><td>Audited electronic and harmonic baseline; conditional pairing estimates. Metastability and disorder remain unresolved.</td></tr>
    <tr><td class="material-cell">DC-002<br>@@NA@@<small>O3 / R3m</small></td><td>V3-CrossChecked, reported<small>Legacy Tier-3 / 4 Dec 2026</small></td><td>Relaxed O3 coordinates and T389 calculation records available. Conditional pairing, finite-pool metastability and synthesis limitations retained.</td></tr>
    <tr><td class="material-cell">DC-003<br><span class="formula">Li<sub>3</sub>Al<sub>2</sub>O<sub>4</sub>B<sub>2</sub>C<sub>2</sub></span><small>C1_3</small></td><td>V2-FullBZ-Matsubara, reported<small>7 Dec 2026 / T393</small></td><td>Verified 13/39-atom geometry; PBE electronic and sampled phonon evidence. Calibrated two-band estimate 62.3-65.8 K; 3D phonon convergence and independent cross-checks remain open.</td></tr>
  </tbody></table></div>
  <details class="source-disclosure"><summary>Why the Li₂ analogue is now a negative control</summary><div>@@FIG_NEGATIVE@@</div></details>
  <details class="source-disclosure"><summary>Historical candidates and counterexamples</summary><div><p>These earlier entries are retained for provenance and are not counted as additional current DC candidates.</p><div class="table-wrap"><table><thead><tr><th>Material</th><th>Historical status</th><th>Evidence and limitations</th></tr></thead><tbody>    <tr><td class="material-cell">@@LI2@@<small>S2</small></td><td>Earlier Tier-2</td><td>Direct phonon instability identified in v1.1; retained as a negative control, not a stable pairing prediction.</td></tr>
    <tr><td class="material-cell">@@NA@@<small>S2, distinct from O3</small></td><td>Tier-2, reported</td><td>Earlier candidate with a reported shear instability. Distinct from the O3 structure and its evidence.</td></tr>
    <tr><td class="material-cell"><span class="formula">Li<sub>1.5</sub>Mg<sub>0.5</sub>AlO<sub>2</sub>B<sub>2</sub></span></td><td>Tier-1, reported</td><td>Early-stage candidate; no verified pairing temperature is presented here.</td></tr>
    <tr><td class="material-cell"><span class="formula">Al<sub>8</sub>O<sub>8</sub>CN</span></td><td>Tier-1, reported</td><td>Reported bulk pairing estimate about 1.7 K, below the current register's 10 K criterion. Retained as a structural reference.</td></tr>
</tbody></table></div></div></details>
  <div class="prose"><h3>The next decisive tests</h3></div><ul class="next-tests"><li><strong>Resolve the pairing scale:</strong> dense k/q sampling, broadening convergence and anisotropic pairing calculations.</li><li><strong>Test the real material configurations:</strong> complete mixed-cell phonons, disorder-specific coupling and scattering.</li><li><strong>Challenge stability and synthesis:</strong> expand the competing-phase pool, evaluate anharmonicity and test proposed growth interfaces.</li><li><strong>Extend the Na-O3 baseline:</strong> independently reproduce the phonon and defect checks and test the proposed epitaxial interface.</li></ul>
</section>
</article></div>
<section class="resources" id="resources" aria-labelledby="resources-title"><h2 id="resources-title">Read the paper. Inspect the evidence.</h2>
  <div class="resource-grid"><div class="resource-feature"><h3>Author preprint</h3><p>From Strong-Bond Metallization to LiMgAlO₂B₂: Mechanistic Large Language Model and Lightweight DFT Co-Design of Polar Aluminum-Oxyboride Superconductor Candidates.</p><p>Jian Zhou<br>v1.1, Funding declaration added / 6 December 2026<br>Preprint. Not peer reviewed.</p><div class="actions"><a class="button" href="https://zenodo.org/records/24893810" target="_blank" rel="noopener">Read the preprint ↗</a><a class="button secondary" href="@@PREPRINTPDF@@" download>Download PDF ↓</a></div></div>
    <div class="resource-links"><div><a href="https://github.com/JackZH26/al-o-superconductivity/blob/38768c588e947fb5059ca3d7c9d6364588cda433/README.md" target="_blank" rel="noopener">Latest project research ↗</a><span>DC-001 to DC-003 / pinned 7 December checkpoint</span></div><div><a href="assets/structures/Discovery_Candidates_38768c5_CIFs.zip" download>Standard CIF package ↓</a><span>Seven original CIFs, including the extra Na-O3 primitive cell; upstream SHA256 manifest included</span></div><div><a href="assets/structures/SHA256SUMS.txt" download>CIF SHA256 checksums ↓</a><span>Checksums for the individual files hosted here</span></div><div><a href="assets/structures/DC-003_C1_3_Li3Al2O4B2C2_R3barM_PBE_prim.cif" download>DC-003 / primitive CIF ↓</a><span>PBE / 13 atoms</span></div><div><a href="assets/structures/DC-003_C1_3_Li3Al2O4B2C2_R3barM_PBE_conv_hex.cif" download>DC-003 / conventional CIF ↓</a><span>PBE / 39 atoms</span></div><div><a href="assets/sources/dc003-evidence.json" target="_blank">DC-003 evidence record ↗</a><span>Model assumptions, negative modes and source discrepancies</span></div><div><a href="@@SUPPLEMENTPDF@@" download>Supplementary information ↓</a><span>PDF / tables and additional tests</span></div><div><a href="https://doi.org/10.5281/zenodo.24809562" target="_blank" rel="noopener">v1.1 data & code ↗</a><span>Companion archive cited by the preprint</span></div><div><a href="@@REPO@@" target="_blank" rel="noopener">Research repository ↗</a><span>Reproduction scripts and provenance</span></div><div><a href="assets/structures/LiMgAlO2B2_S2_PBE.cif" download>Li-S2 structure / PBE ↓</a><span>Seven-atom primitive CIF</span></div><div><a href="assets/structures/LiMgAlO2B2_S2_PBEsol.cif" download>Li-S2 structure / PBEsol ↓</a><span>Independent relaxed geometry</span></div><div><a href="assets/structures/NaMgAlO2B2_O3_R3m_conv21_PBE_PAW_T389.cif" download>Na-O3 structure / PBE ↓</a><span>21-atom conventional cell / ABC stacking</span></div><div><a href="assets/structures/NaMgAlO2B2_O3_R3m_conv21_PBEsol_ONCV_T389.cif" download>Na-O3 structure / PBEsol ↓</a><span>Independent relaxed geometry</span></div><div><a href="assets/sources/na-o3-evidence.json" target="_blank">Na-O3 evidence record ↗</a><span>Calculation conditions and limitations</span></div><div><a href="assets/asset-manifest.json" target="_blank">Asset provenance ↗</a><span>Source commits, checksums and versions</span></div></div>
  </div>
  <div class="citation-box"><p id="citation-text">Jian Zhou (2026). From Strong-Bond Metallization to LiMgAlO₂B₂: Mechanistic Large Language Model and Lightweight DFT Co-Design of Polar Aluminum-Oxyboride Superconductor Candidates. Author preprint, v1.1. Zenodo. https://doi.org/10.5281/zenodo.24893810</p><button class="button secondary" id="copy-citation" type="button">Copy citation</button></div><p id="copy-status" class="pairing-note" role="status"></p><textarea class="citation-fallback" id="citation-fallback" aria-label="Citation text, select and copy" readonly hidden></textarea>
  <p class="tier-note">The manuscript preprint and the data/code archive have distinct DOIs. Figures and text are credited to Jian Zhou and the research repository under CC BY 4.0; the crystal renderer is reused under MIT. The page distinguishes the audited Li manuscript from the later Na-O3 T389 and DC-003 T393 records. Research update: 7 December 2026, source commit 38768c5. <a href="assets/sources/RESEARCH_LICENSE.txt" target="_blank">Research license</a>.</p>
</section>
<dialog class="dialog" id="figure-dialog" aria-labelledby="figure-dialog-title"><div class="dialog-bar"><strong id="figure-dialog-title">Research figure</strong><div class="dialog-actions"><button class="small-button" id="figure-zoom" type="button" aria-pressed="false">Zoom in</button><a id="figure-download" download>Download SVG</a><button class="small-button" id="figure-close" type="button">Close</button></div></div><div class="dialog-content" id="figure-dialog-content"><img id="figure-dialog-image" alt=""></div></dialog>
'''

replacements = {
    "LI": LI, "NA": NA, "LI2": LI2, "MG": MG, "NAV": nav,
    "PREPRINTPDF": MANIFEST.get("preprint_pdf", "assets/papers/manuscript_v11.pdf"),
    "SUPPLEMENTPDF": MANIFEST.get("preprint_supplement", "assets/papers/supplementary_v11.pdf"),
    "REPO": REPO, "TABS": tabs,
}
replacements.update({"FIG_" + k.upper(): v for k, v in figures.items()})
for _ in range(3):
    for key, value in replacements.items():
        page = page.replace("@@" + key + "@@", value)
assert "@@" not in page
assert "\u2014" not in page and "\u2013" not in page
page = page.replace('"assets/', '"/discovery-research/')
# Trusted, version-controlled editorial HTML only; no API or user-supplied markup.
(FRONTEND / "content/discovery/article.ts").write_text("// Generated by scripts/discovery-editorial-build.py.\nexport const researchArticle = " + json.dumps(page, ensure_ascii=False) + ";\n")
print("Built Discovery article:", len(page.encode()), "bytes")
