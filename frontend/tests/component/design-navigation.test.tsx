import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DiscoveryNav } from "@/components/DiscoveryNav";
import DiscoveryPage from "@/app/discovery/page";
import { Brand } from "@/components/Brand";

// Browser tests exercise actual geometry loading and controls. This suite checks
// the independently usable server article and site navigation.
vi.mock("@/components/discovery/editorial/ResearchEnhancer", () => ({ ResearchEnhancer: () => null }));

describe("SCLib research navigation", () => {
  it("keeps documentation reachable on its own canonical routes", () => {
    render(<DiscoveryNav />);
    expect(screen.getByRole("navigation", { name: "Research and documentation" })).toBeVisible();
    expect(screen.getByRole("link", { name: "Discovery" })).toHaveAttribute("href", "/discovery");
    expect(screen.getByRole("link", { name: "Data & methodology" })).toHaveAttribute("href", "/docs/data");
    expect(screen.getByRole("link", { name: "API reference" })).toHaveAttribute("href", "/docs/api");
  });
  it("renders research and scientific limits without waiting for a research API", () => {
    render(<DiscoveryPage />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Strong-bond metallization");
    expect(screen.getByText(/Synthesis and superconductivity have not been experimentally verified/)).toBeVisible();
    expect(screen.getByRole("tab", { name: /NaMgAlO2B2/ })).toBeVisible();
    expect(document.querySelector(".byline")).toBeNull();
    expect(document.querySelector("#discovery-source-candidates")).toBeNull();
  });
  it("publishes the eight research chapters with distinct preprint and Na evidence", () => {
    render(<DiscoveryPage />);
    const nav = document.querySelector(".chapter-nav") as HTMLElement;
    expect(within(nav).getAllByRole("link").filter(link => link.getAttribute("href")?.startsWith("#"))).toHaveLength(8);
    expect(screen.getAllByRole("link", { name: /Read the preprint/ })[0]).toHaveAttribute("href", "https://zenodo.org/records/24893810");
    expect(screen.getByRole("link", { name: /Na-O3 evidence record/ })).toHaveAttribute("href", "/discovery-research/sources/na-o3-evidence.json");
  });
  it("gives the approved brand an accessible name", () => {
    render(<Brand />);
    expect(screen.getByRole("img", { name: "SCLib" })).toHaveAttribute("src", "/brand/logo.svg");
  });
});
