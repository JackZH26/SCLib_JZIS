import type { Metadata } from "next";
import { ResearchEnhancer } from "@/components/discovery/editorial/ResearchEnhancer";
import { researchArticle } from "@/content/discovery/article";
import { absoluteUrl } from "@/lib/seo";
import "./research-feature.css";

export const metadata: Metadata = {
  title: "Discovery | Strong-bond metallization",
  description: "Explore DC-001 Li-S2, DC-002 Na-O3 and the DC-003 C1_3 candidate register, with interactive structures, traceable computational evidence and open research questions.",
  alternates: { canonical: absoluteUrl("/discovery") },
  openGraph: { url: absoluteUrl("/discovery"), type: "article" },
};

export default function DiscoveryPage() {
  const base = process.env.NEXT_PUBLIC_BASE_PATH || "";
  // Trusted, reviewed editorial HTML; no request parameters or API output.
  const html = researchArticle.replaceAll('"/discovery-research/', `"${base}/discovery-research/`);
  return <>
    <main id="discovery-feature" className="discovery-feature" data-asset-base={`${base}/discovery-research`}
      dangerouslySetInnerHTML={{ __html: html }} />
    <ResearchEnhancer />
  </>;
}
