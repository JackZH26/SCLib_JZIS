import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { MaterialsVNext, MaterialsVNextResults } from "@/components/MaterialsVNext";
import MaterialDetailPage, { generateMetadata } from "@/app/materials/[id]/page";
import { getMaterial, getMaterialsDataset, listAdmittedTcResults, me, PUBLIC_API_BASE } from "@/lib/api";
import { admittedTcLabel, tcSourceQualificationLabels, type AdmittedTcPage, type AdmittedTcResult, type TcSourceQualification } from "@/lib/materials-vnext";

import publicScopeViews from "../helpers/aps-source-qualifications-public.json";
import graphicalEvidenceViews from "../helpers/aps-graphical-evidence-public.json";

vi.mock("@/lib/api", async importOriginal => ({ ...await importOriginal<typeof import("@/lib/api")>(), listAdmittedTcResults: vi.fn(), getMaterial: vi.fn(), getMaterialsDataset: vi.fn(), me: vi.fn() }));
const result = (overrides: Partial<AdmittedTcResult> = {}): AdmittedTcResult => ({
  id: "claim-1", material_id: "source:sample", formula: "FeSe", compositions: [{ formula: "FeSe", basis: "nominal" }],
  sample_label: "S1", sample_form: "thin film", substrate: "SrTiO3", value_kelvin: 23,
  value_lower_kelvin: null, value_upper_kelvin: null, value_relation: "exact",
  quantity: { raw: "23 K", unit: "K", approximate: false }, criterion: "onset", method: "resistivity",
  method_raw: null, measurement_context: "in zero field", pressure_regime: "unknown", pressure_gpa: null, pressure_raw: null,
  paper_id: "arxiv:2301.04984", paper_title: "Synthetic read-contract fixture", source_url: "https://arxiv.org/pdf/2301.04984v2",
  source_versions: ["v2"], evidence: [{ locator: "pdf_page:3", page: 3, quote_sha256: "a".repeat(64), field_paths: ["tc"] }],
  validity_status: "pending", review: { quality_status: "model_source_checked", per_record_checked: true, independent_expert_review: false, complete_paper: false },
  ...overrides,
});
const page = (items = [result()]): AdmittedTcPage => ({ items, total: items.length, paper_count: 1, material_count: 1, limit: 50, offset: 0, dataset: "materials-production90/1", count_scope: "Matching reported results" });
beforeEach(() => { vi.resetAllMocks(); vi.mocked(me).mockResolvedValue({ id: "owned-member" } as Awaited<ReturnType<typeof me>>); vi.mocked(getMaterialsDataset).mockRejectedValue(new Error("not prepared")); });
afterEach(() => { cleanup(); vi.unstubAllEnvs(); });

it.each([
  ["FeSe", undefined, "FeSe reported superconducting transitions"],
  ["\\pccox{1.85}{0.15}\\xspace", "Pr$_{1.85}$Ce$_{0.15}$CuO$_4$", "Pr1.85Ce0.15CuO4 reported superconducting transitions"],
  ["Mg$_{10}$Ir$_{19}$B$_{16}$", undefined, "Mg10Ir19B16 reported superconducting transitions"],
  ["\\unknownMaterialMacro", undefined, "Material results"],
])("uses resolved plain notation in the real metadata route: %s", async (formula, displayFormula, title) => {
  vi.stubEnv("MATERIALS_VNEXT_ENABLED", "true");
  const row=result({ formula: formula!, display: displayFormula ? { formula: displayFormula } : undefined });
  const before=JSON.stringify(row);
  vi.mocked(listAdmittedTcResults).mockResolvedValue(page([row]));
  const metadata=await generateMetadata({ params: Promise.resolve({ id: "source%3Asample" }) });
  expect(metadata.title).toBe(title);
  expect(JSON.stringify(row)).toBe(before);
  expect(getMaterial).not.toHaveBeenCalled();
});

it("shows source-bound composition concerns alongside the unchanged observation", () => {
  const row=result({ formula: "Bi2Sr2CaCuO8", value_kelvin: 74, display: {
    formula: "Bi$_2$Sr$_2$CaCuO$_8$", formula_note: "Source stoichiometry requires review: the paper omits the Cu subscript.",
  }});
  const before=JSON.stringify(row);
  render(<MaterialsVNextResults data={page([row])} />);
  expect(screen.getByText(/Source stoichiometry requires review/)).toBeVisible();
  expect(screen.getByText("74 K")).toBeInTheDocument();
  expect(JSON.stringify(row)).toBe(before);
});

it("retains equal Tc results with different samples and criteria, with English evidence and pressure labels", () => {
  render(<MaterialsVNextResults data={page([result(), result({ id: "claim-2", sample_label: "S2", criterion: "zero_resistance" })])} />);
  expect(screen.getAllByRole("row")).toHaveLength(3);
  expect(screen.getAllByRole("link", { name: "FeSe" })[0]).toHaveAttribute("href", "/materials/source%3Asample");
  expect(screen.getAllByText("23 K")).toHaveLength(4); // displayed value and preserved raw token per result
  expect(screen.getByText("Onset")).toBeInTheDocument();
  expect(screen.getByText("Zero resistance")).toBeInTheDocument();
  expect(screen.getByText("S2")).toBeInTheDocument();
  expect(screen.getAllByText("Pressure not reported")).toHaveLength(2);
  expect(screen.queryByText("Ambient pressure")).not.toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: "Read source, page 3" })[0]).toHaveAttribute("href", "https://arxiv.org/pdf/2301.04984v2#page=3");
  expect(document.body).toHaveTextContent("Source version: v2");
  expect(document.body).toHaveTextContent("Independent domain review is pending");
  expect(document.body.textContent).not.toMatch(/[\u4e00-\u9fff]/);
});

it.each((publicScopeViews as TcSourceQualification[]).filter((q, i, all) => all.findIndex(x => x.kind === q.kind) === i))(
  "shows the reviewed $kind qualification in English without exposing private provenance", q => {
    const figure = q.kind === "approximate_figure_value";
    render(<MaterialsVNextResults data={page([result({ paper_id: "aps:10.1103/5qvz-d3vl",
      source_url: "https://doi.org/10.1103/5qvz-d3vl", source_versions: [],
      value_kelvin: 3.8, quantity: { raw: "approximately 3.8 K", unit: "K", approximate: figure },
      criterion: "unspecified", criterion_raw: figure ? "1% of Rn" : null,
      pressure_regime: "unknown", measurement_context: null,
      source_qualifications: [q],
      evidence: [{ locator: "pdf_page:2", page: 2, quote_sha256: "a".repeat(64), field_paths: ["tc"] }],
    })])} />);
    expect(screen.getByText(tcSourceQualificationLabels[q.kind])).toBeInTheDocument();
    expect(screen.getByText(q.summary)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open publisher record" })).toHaveAttribute("href", "https://doi.org/10.1103/5qvz-d3vl");
    expect(document.body).toHaveTextContent("Source page 2");
    expect(document.body).toHaveTextContent("Source version: Not supplied");
    expect(document.body).not.toHaveTextContent("Source version: v1");
    if (figure) {
      expect(screen.getByText("≈ 3.8 K")).toBeInTheDocument();
      expect(document.body).toHaveTextContent("Earlier source check (original text): indeterminate");
      expect(document.body).toHaveTextContent("Earlier source check (superseded zero-resistance interpretation): incorrect");
    }
    expect(document.body.textContent).not.toMatch(/[\u4e00-\u9fff]|\/Users\/|\/data\/|provider_response/);
  });

it("keeps a full page and figure detail distinct without inventing a text quotation or PDF link", () => {
  const example = graphicalEvidenceViews[0];
  render(<MaterialsVNextResults data={page([result({ formula: "2H-Ta2S3Se", sample_label: "Device 1",
    paper_id: "aps:10.1103/5qvz-d3vl", source_url: "https://doi.org/10.1103/5qvz-d3vl", source_versions: [],
    value_kelvin: 3.8, quantity: { raw: "approximately 3.8 K", unit: "K", approximate: true },
    criterion: "unspecified", criterion_raw: "1% of Rn", pressure_regime: "unknown", measurement_context: null,
    source_qualifications: [example.qualification as TcSourceQualification],
    evidence: example.evidence as AdmittedTcResult["evidence"],
  })])} />);
  const links = screen.getAllByRole("link", { name: "Open publisher record" });
  expect(links).toHaveLength(2);
  for (const link of links) expect(link).toHaveAttribute("href", "https://doi.org/10.1103/5qvz-d3vl");
  expect(document.body).toHaveTextContent("Figure1(b) · full page image");
  expect(document.body).toHaveTextContent("Figure1(b) · figure detail");
  expect(document.body).toHaveTextContent("Extracted text wording:");
  expect(document.body).not.toHaveTextContent("Tc as written:");
  expect(screen.getByText("≈ 3.8 K")).toBeInTheDocument();
  expect(example.evidence.every(e => e.quote_sha256 === null && e.evidence_kind === "figure")).toBe(true);
  expect(document.body.textContent).not.toMatch(/[\u4e00-\u9fff]|\/Users\/|\/data\/|provider_response/);
});

it.each([
  ["KNi$_2$S$_2$", 2, "KNi2S2"],
  ["PrFeAsO$_{0.60}$F$_{0.12}$", 2, "PrFeAsO0.60F0.12"],
  ["Bi$_2$Sr$_2$CuO$_{6+\\delta}$", 3, "Bi2Sr2CuO6+δ"],
])("renders reported TeX subscripts for %s while preserving the raw composition", (formula, subscripts, accessibleLabel) => {
  const data = page([result({ formula, compositions: [{ formula, basis: "unresolved" }] })]);
  const { container } = render(<MaterialsVNextResults data={data} />);
  const materialLink = container.querySelector('a[href="/materials/source%3Asample"]')!;
  expect(materialLink).toHaveAccessibleName(accessibleLabel);
  for (const math of materialLink.querySelectorAll('.katex-html')) expect(math.textContent).not.toMatch(/[$_\\]/);
  expect(materialLink.querySelectorAll(".msupsub")).toHaveLength(subscripts);
  expect(materialLink.querySelector(".katex-error")).toBeNull();
  expect(container.querySelectorAll('span[role="math"]')).toHaveLength(2);
  expect(data.items[0].formula).toBe(formula);
  expect(document.body).toHaveTextContent("Reported composition:");
});

it("uses the reported formula renderer in the material heading", async () => {
  vi.mocked(listAdmittedTcResults).mockResolvedValue(page([result({ formula: "KNi$_2$S$_2$" })]));
  await act(async () => { render(await MaterialsVNext({ searchParams: {}, materialId: "source:sample" })); });
  const heading = screen.getByRole("heading", { level: 1 });
  for (const math of heading.querySelectorAll('.katex-html')) expect(math.textContent).not.toMatch(/[$_]/);
  expect(heading.querySelectorAll(".msupsub")).toHaveLength(2);
});

it.each([
  ["unspecified", "R(Tc)=0.5 R(10 K)", "Criterion not classified"],
  ["midpoint", "R(Tc)=0.5 R(10 K)", "Midpoint"],
  ["unspecified", null, "Not specified"],
])("preserves the reported criterion with an English label for %s", (criterion, criterion_raw, label) => {
  render(<MaterialsVNextResults data={page([result({ criterion: criterion!, criterion_raw })])} />);
  expect(screen.getByText(label!)).toBeInTheDocument();
  if (criterion_raw) {
    expect(screen.getByText(criterion_raw)).toBeInTheDocument();
    expect(document.body).toHaveTextContent("Reported criterion:");
  } else {
    expect(document.body).not.toHaveTextContent("Reported criterion:");
  }
  expect(document.body.textContent).not.toMatch(/[\u4e00-\u9fff]/);
});

it.each([
  ["lt", null, 0.5, "< 0.5 K"], ["le", null, 0.5, "≤ 0.5 K"],
  ["gt", 4, null, "> 4 K"], ["ge", 4, null, "≥ 4 K"], ["interval", 4, 6, "4–6 K"],
])("preserves the %s relation without inventing a midpoint", (relation, lower, upper, expected) => {
  expect(admittedTcLabel(result({ value_relation: relation as string, value_kelvin: null,
    value_lower_kelvin: lower as number | null, value_upper_kelvin: upper as number | null }))).toBe(expected);
});

it("does not label every result in a passing batch as individually checked", () => {
  render(<MaterialsVNextResults data={page([result({ review: { quality_status: "batch_sampled", per_record_checked: false, independent_expert_review: false, complete_paper: false } })])} />);
  expect(screen.getByText("Batch sample passed")).toBeInTheDocument();
  expect(screen.queryByText("Model source checked")).not.toBeInTheDocument();
  expect(document.body).toHaveTextContent("it has not been checked individually");
});

it("explains individual admission in English without claiming the original batch passed", async () => {
  vi.mocked(listAdmittedTcResults).mockResolvedValue(page([result({ review: {
    quality_status: "model_source_checked", per_record_checked: true,
    admission_route: "individual_source_check", batch_qualified: false,
    independent_expert_review: false, complete_paper: false,
  } })]));
  await act(async () => { render(await MaterialsVNext({ searchParams: {} })); });
  expect(document.body).toHaveTextContent("or an individual check against the original paper");
  expect(screen.getByText("Model source checked")).toBeInTheDocument();
  expect(screen.queryByText("Batch sample passed")).not.toBeInTheDocument();
  expect(document.body.textContent).not.toMatch(/[\u4e00-\u9fff]/);
});

it.each([{ pressure: "ambient" }, { criterion: "made_up" }, { page: "-1" }, { page: "abc" }, { q: ["FeSe", "MgB2"] }, { ambient_sc: "true" }])("rejects invalid filters before fetching: %j", async searchParams => {
  await act(async () => { render(await MaterialsVNext({ searchParams })); });
  expect(screen.getByRole("alert")).toHaveTextContent("Invalid filters");
  expect(listAdmittedTcResults).not.toHaveBeenCalled();
});

it("passes valid filters to the canonical reader and preserves a preview base path", async () => {
  vi.stubEnv("NEXT_PUBLIC_BASE_PATH", "/preview");
  vi.mocked(listAdmittedTcResults).mockResolvedValue({ ...page(), total: 151, offset: 100 });
  await act(async () => { render(await MaterialsVNext({ searchParams: { q: "FeSe", pressure: "unknown", criterion: "onset", page: "2" } })); });
  expect(listAdmittedTcResults).toHaveBeenCalledWith({ q: "FeSe", pressure: "unknown", criterion: "onset", offset: 100, limit: 50 });
  expect(screen.getByRole("button", { name: "Apply filters" }).closest("form")).toHaveAttribute("action", "/preview/materials");
  expect(screen.getByRole("link", { name: "Previous" })).toHaveAttribute("href", "/materials?page=1&q=FeSe&pressure=unknown&criterion=onset");
});

it("handles the last page and an expired page number without impossible page totals", async () => {
  vi.mocked(listAdmittedTcResults).mockResolvedValue({ ...page(), total: 51, offset: 50 });
  await act(async () => { render(await MaterialsVNext({ searchParams: { page: "1" } })); });
  expect(screen.getByLabelText("Page 2 of 2")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Next", exact: true })).toBeNull();
  cleanup();
  vi.mocked(listAdmittedTcResults).mockResolvedValue({ ...page([]), total: 51, offset: 100 });
  await act(async () => { render(await MaterialsVNext({ searchParams: { page: "2", family: "cuprate" } })); });
  expect(screen.getByRole("link", { name: "Return to first page" })).toHaveAttribute("href", "/materials?page=0&family=cuprate");
  expect(document.body).not.toHaveTextContent("Page 3 / 2");
});

it("renders an English empty state and a separate load failure", async () => {
  vi.mocked(listAdmittedTcResults).mockResolvedValue(page([]));
  await act(async () => { render(await MaterialsVNext({ searchParams: {} })); });
  expect(screen.getByRole("status")).toHaveTextContent("No reported results match these filters");
  cleanup();
  vi.mocked(listAdmittedTcResults).mockRejectedValue(new Error("unavailable"));
  await act(async () => { render(await MaterialsVNext({ searchParams: {} })); });
  expect(screen.getByRole("alert")).toHaveTextContent("Reported results could not be loaded");
});

it("resets form values with URL filters after a client-side Clear navigation", async () => {
  vi.mocked(listAdmittedTcResults).mockResolvedValue(page());
  const view = await act(async () => render(await MaterialsVNext({ searchParams: { pressure: "nonambient", q: "FeSe" } })));
  expect(screen.getByRole("textbox")).toHaveValue("FeSe");
  expect(screen.getByDisplayValue("Reported nonambient")).toHaveValue("nonambient");
  await act(async () => { view.rerender(await MaterialsVNext({ searchParams: {} })); });
  expect(screen.getByRole("textbox")).toHaveValue("");
  expect(screen.getByDisplayValue("All pressures")).toHaveValue("");
});

it("opens the real material detail route with canonical results and keeps filtering within that material", async () => {
  vi.stubEnv("MATERIALS_VNEXT_ENABLED", "true");
  vi.mocked(listAdmittedTcResults).mockResolvedValue({ ...page(), total: 60 });
  await act(async () => { render(await MaterialDetailPage({ params: Promise.resolve({ id: "source%3Asample" }), searchParams: Promise.resolve({ criterion: "onset" }) })); });
  expect(getMaterial).not.toHaveBeenCalled();
  expect(listAdmittedTcResults).toHaveBeenCalledWith({ material_id: "source:sample", q: "", pressure: "", criterion: "onset", offset: 0, limit: 50 });
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("FeSe");
  expect(screen.getByRole("link", { name: "Browse all materials" })).toHaveAttribute("href", "/materials");
  expect(screen.getByRole("link", { name: "Clear", exact: true })).toHaveAttribute("href", "/materials/source%3Asample");
  expect(screen.getByRole("link", { name: "Next", exact: true })).toHaveAttribute("href", "/materials/source%3Asample?page=1&criterion=onset");
  expect(screen.getByRole("button", { name: "Apply filters" }).closest("form")).toHaveAttribute("action", "/materials/source%3Asample");
  expect(getMaterialsDataset).not.toHaveBeenCalled();
});

it("offers versioned full dataset downloads with English scope and training guidance", async () => {
  vi.mocked(listAdmittedTcResults).mockResolvedValue(page());
  vi.mocked(getMaterialsDataset).mockResolvedValue({ version: "a".repeat(64), created_at: "2026-10-28T10:57:52Z", paper_count: 850,
    files: { results: { rows: 1739, columns: 43, sha256: "b".repeat(64) }, evidence: { rows: 5105, columns: 8, sha256: "c".repeat(64) }, training: { rows: 1680, columns: 28, sha256: "d".repeat(64) } },
    source_scope: "Selected source assertions; no complete-paper recall claim.",
    training_policy: "Primary experimental scalar Tc; no midpoint is imputed.",
    grouping_policy: "Use the supplied split; unseen-composition performance is not established.",
  });
  await act(async () => { render(await MaterialsVNext({ searchParams: { q: "FeSe" } })); });
  fireEvent.click(screen.getByRole("button", { name: "Show dataset downloads" }));
  for (const [label, kind] of [["Results CSV", "results"], ["Evidence CSV", "evidence"], ["Training CSV", "training"]]) {
    expect(await screen.findByRole("link", { name: label })).toHaveAttribute("href", `${PUBLIC_API_BASE}/materials/dataset/${"a".repeat(64)}/${kind}`);
  }
  expect(document.body).toHaveTextContent("1,739 results from 850 papers");
  expect(document.body).toHaveTextContent("Page filters do not change these downloads");
  expect(document.body).toHaveTextContent("Use only feature columns as model inputs");
  expect(document.body).toHaveTextContent("Oct 28, 2026");
  expect(document.body.textContent).not.toMatch(/[\u4e00-\u9fff]/);
});

it("keeps result browsing available while a stale download snapshot is being refreshed", async () => {
  vi.mocked(listAdmittedTcResults).mockResolvedValue(page());
  await act(async () => { render(await MaterialsVNext({ searchParams: {} })); });
  fireEvent.click(screen.getByRole("button", { name: "Show dataset downloads" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Dataset downloads could not be loaded");
  expect(screen.queryByRole("link", { name: "Training CSV" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "FeSe" })).toBeInTheDocument();
});

it("renders the source Bi-2212 notation and math across sample, method and criterion fields", () => {
  const formula = String.raw`\mathrm{Bi_{2-x}Pb_xSr_2CaCu_2O_{8+ \delta }}`;
  const { container } = render(<MaterialsVNextResults data={page([result({ formula, family: "cuprate",
    compositions: [{ formula, basis: "unresolved" }],
    sample_label: String.raw`sample 2; overd. ($\mathrm{O_2}$); x = 0.27`,
    criterion_raw: String.raw`an idealized jump at $T_{\rm c}$`,
    method_raw: String.raw`specific heat $C_{p}(T)$`,
    substrate: String.raw`$\mathrm{SrTiO_3}$`,
  })])} />);
  for (const math of container.querySelectorAll('.katex-html')) expect(math.textContent).not.toMatch(/\\mathrm|\\delta|\$|\\rm/);
  expect(container.querySelectorAll('math').length).toBeGreaterThanOrEqual(6);
  expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(6);
  expect(screen.getByText("Cuprates")).toBeInTheDocument();
  expect(container.textContent).toContain("x = 0.27");
});

it("keeps family filtering, totals and pagination consistent", async () => {
  vi.mocked(listAdmittedTcResults).mockResolvedValue({ ...page(), total: 13282 });
  await act(async () => { render(await MaterialsVNext({ searchParams: { family: "cuprate", page: "1", pressure: "unknown" } })); });
  expect(screen.getByLabelText("Material family")).toHaveValue("cuprate");
  expect(screen.getByLabelText("Page 2 of 266")).toHaveTextContent("Page 2 / 266");
  expect(listAdmittedTcResults).toHaveBeenCalledWith(expect.objectContaining({ family: "cuprate", offset: 50 }));
  expect(screen.getByRole("link", { name: "Next", exact: true })).toHaveAttribute("href", "/materials?page=2&pressure=unknown&family=cuprate");
  expect(document.body.textContent).not.toMatch(/[\u4e00-\u9fff]/);
});

it("renders results without waiting for download verification", async () => {
  let finish!: (value: null) => void;
  vi.mocked(getMaterialsDataset).mockReturnValue(new Promise(resolve => { finish = resolve; }));
  vi.mocked(listAdmittedTcResults).mockResolvedValue(page());
  await act(async () => { render(await MaterialsVNext({ searchParams: {} })); });
  expect(screen.getByRole("link", { name: "FeSe" })).toBeInTheDocument();
  expect(getMaterialsDataset).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Show dataset downloads" }));
  expect(screen.getByText("Loading downloads…")).toBeInTheDocument();
  await act(async () => { finish(null); });
  expect(await screen.findByText("Downloads will be available after the latest dataset update is prepared.")).toBeInTheDocument();
});
