import type { Metadata } from "next";
import { ResearchEnhancer } from "@/components/discovery/editorial/ResearchEnhancer";
import { researchArticle } from "@/content/discovery/article";
import { absoluteUrl } from "@/lib/seo";
import "./research-feature.css";

export const metadata: Metadata = {
  title: "Discovery | Strong-bond metallization",
  description: "Explore Li-S2 and Na-O3 aluminum oxyboride candidates: interactive relaxed crystal structures, first-principles evidence, conditional pairing estimates and experimental limitations.",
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
