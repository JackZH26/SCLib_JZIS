"use client";

import { useEffect } from "react";
import { mountResearchFeature } from "./interactions";

/** The article is server rendered; only the figure and crystal controls hydrate. */
export function ResearchEnhancer() {
  useEffect(() => {
    const root = document.getElementById("discovery-feature");
    if (!root) return;
    const request = new AbortController();
    let unmount: (() => void) | undefined;
    const base = root.dataset.assetBase;
    const names = ["li-geometry", "na-geometry", "na-conventional-geometry"];
    Promise.all(names.map(async name => {
      const response = await fetch(`${base}/models/${name}.json`, { signal: request.signal });
      if (!response.ok) throw new Error(`Crystal geometry: ${response.status}`);
      return response.json();
    })).then(([li, na, naConventional]) => {
      if (!request.signal.aborted) unmount = mountResearchFeature(root, { li, na, naConventional });
    }).catch(error => {
      if (request.signal.aborted) return;
      console.error("Research viewer initialization failed", error);
      const hint = root.querySelector("#model-hint");
      if (hint) hint.textContent = "The interactive geometry could not load. Download the relaxed CIF below or reload this page.";
    });
    return () => { request.abort(); unmount?.(); };
  }, []);
  return null;
}
