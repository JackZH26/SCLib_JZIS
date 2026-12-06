"""Public source links from source-native identities; never expose private APS files."""

import re
from urllib.parse import quote


def source_url(paper, source_versions):
    source, paper_id = paper["paper_source"], paper["paper_id"]
    if source == "aps":
        doi = paper.get("doi") or paper.get("external_id")
        if (
            not isinstance(doi, str)
            or any(ord(c) < 33 or ord(c) == 127 for c in doi)
            or not re.fullmatch(r"10\.\d{4,9}/[^\s\\]+", doi)
            or paper.get("id_scheme") != "doi"
            or paper_id.lower() != "aps:" + doi.lower()
            or any(
                value and value.lower() != doi.lower()
                for value in (paper.get("doi"), paper.get("external_id"))
            )
        ):
            raise ValueError("APS source DOI identity mismatch")
        return "https://doi.org/" + quote(doi, safe="/")
    if source == "arxiv" and paper_id.startswith("arxiv:"):
        version = source_versions[0] if len(source_versions) == 1 else ""
        version = version if re.fullmatch(r"v[1-9]\d*", version) else ""
        return "https://arxiv.org/pdf/" + quote(paper_id.removeprefix("arxiv:"), safe="/") + version
    raise ValueError("Unsupported canonical paper source identity")
