"use client";

import { useEffect } from "react";
import { mountResearchFeature } from "./interactions";
import registry from "@/content/discovery/candidates.json";

/** The article is server rendered; only the figure and crystal controls hydrate. */
export function ResearchEnhancer() {
  useEffect(() => {
    const root = document.getElementById("discovery-feature");
    if (!root) return;
    const request = new AbortController();
    let unmount: (() => void) | undefined;
    const base = root.dataset.assetBase;
    const names = [...new Set(registry.candidates.flatMap(c => c.variants.map(v => v.model)))];
    Promise.all(names.map(async name => {
      try {
        const response = await fetch(`${base}/models/${name}.json`, { signal: request.signal });
        if (!response.ok) return [name, null] as const;
        return [name, await response.json()] as const;
      } catch {
        return [name, null] as const;
      }
    })).then(entries => {
      if (!request.signal.aborted) unmount = mountResearchFeature(root, Object.fromEntries(entries), registry.candidates);
    });
    return () => { request.abort(); unmount?.(); };
  }, []);
  return null;
}
