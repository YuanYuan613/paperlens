"""Section-aware academic document parsing and noise filtering.

Key design improvement over naive full-text regex scanning:
- Strips reference/bibliography tails so cited works don't pollute a paper's own labels.
- Isolates Methods / Experiments / Evaluation / Limitations / Data Availability sections
  so "what this paper actually did" is distinguished from Related Work / Introduction mentions.
- Extracts reproducible evidence snippets (char offsets + matched text) for every label.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

SECTION_HEADING_RE = re.compile(
    r"(?im)^(?:\s*(?:\d+(?:\.\d+)*\.?\s+|[IVX]+\.\s+|#+\s+))?"
    r"(abstract|introduction|background|related work|literature review|"
    r"materials? and methods?|methodology|methods?|model(?:ing|ling)?|problem formulation|"
    r"experimental setup|experiments?|empirical (?:study|analysis)|simulation(?: setup| design)?|"
    r"evaluation|results?(?: and discussion)?|discussion|limitations?(?: and future work)?|"
    r"threats? to validity|conclusions?(?: and future work)?|"
    r"data availability|code availability|software availability|availability|"
    r"ethics statement|ethical approval|acknowledg(?:e)?ments?|"
    r"references|bibliography)\s*[:.]?\s*$"
)

REF_CUT_RE = re.compile(
    r"(?im)^(?:\s*(?:\d+\.?\s+|#+\s+))?(references|bibliography|works cited)\s*$"
)

URL_REPO_RE = re.compile(
    r"https?://(?:www\.)?(?:github\.com|gitlab\.com|osf\.io|zenodo\.org|figshare\.com|"
    r"huggingface\.co|codeocean\.com|bitbucket\.org|dataverse\.harvard\.edu)/[^\s)\]>\"',;]+",
    re.I,
)


@dataclass(slots=True)
class ParsedPaper:
    title: str
    abstract: str
    body_no_refs: str
    own_method_text: str
    results_text: str
    limitations_text: str
    availability_text: str
    scope: str  # "fulltext" | "abstract" | "metadata"
    repo_urls: list[str]


def strip_references(text: str) -> str:
    """Cut off the bibliography tail only when it occurs in the back half of the paper."""
    if not text or len(text) < 2500:
        return text or ""
    matches = list(REF_CUT_RE.finditer(text))
    for m in reversed(matches):
        if m.start() >= int(len(text) * 0.45):
            return text[: m.start()]
    return text


def _slice_sections(body: str) -> dict[str, list[str]]:
    buckets: dict[str, list[str]] = {
        "intro": [],
        "methods": [],
        "results": [],
        "limitations": [],
        "availability": [],
        "other": [],
    }
    matches = list(SECTION_HEADING_RE.finditer(body))
    if not matches:
        return buckets

    for idx, m in enumerate(matches):
        heading = m.group(1).lower()
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        chunk = body[start:end].strip()
        if not chunk:
            continue
        if any(k in heading for k in ("reference", "bibliograph", "acknowledg")):
            continue
        if any(k in heading for k in ("method", "model", "formulation", "experiment", "simulation", "setup")):
            buckets["methods"].append(chunk)
        elif any(k in heading for k in ("limitation", "threat")):
            buckets["limitations"].append(chunk)
        elif any(k in heading for k in ("availability",)):
            buckets["availability"].append(chunk)
        elif any(k in heading for k in ("result", "evaluation", "discussion", "conclusion")):
            buckets["results"].append(chunk)
        elif any(k in heading for k in ("intro", "background", "related", "literature")):
            buckets["intro"].append(chunk)
        else:
            buckets["other"].append(chunk)
    return buckets


def extract_limitations_window(body: str, explicit_sections: list[str]) -> str:
    if explicit_sections:
        return "\n\n".join(explicit_sections)[:14_000]
    hits: list[str] = []
    for m in re.finditer(
        r"(?i)\b(limitations?|threats? to validity|caveats?|shortcomings?|weaknesses?)\b",
        body,
    ):
        start = max(0, m.start() - 160)
        end = min(len(body), m.end() + 900)
        hits.append(body[start:end])
        if len(hits) >= 4:
            break
    if hits:
        return "\n\n".join(hits)
    # Fallback to the final 25% of the paper (Discussion / Conclusion / Caveats)
    return body[int(len(body) * 0.75) :][-12000:]


def extract_availability_window(body: str, explicit_sections: list[str]) -> str:
    if explicit_sections:
        return "\n\n".join(explicit_sections)[:6000]
    hits: list[str] = []
    for m in re.finditer(
        r"(?i)(data availability|code availability|software availability|"
        r"available at https?://|github\.com|zenodo\.org|osf\.io|upon reasonable request)",
        body,
    ):
        start = max(0, m.start() - 120)
        end = min(len(body), m.end() + 360)
        hits.append(body[start:end])
        if len(hits) >= 4:
            break
    return "\n\n".join(hits)


def parse_document(title: str, abstract: str, raw_text: str, scope: str) -> ParsedPaper:
    clean_title = (title or "").strip()
    clean_abs = (abstract or "").strip()
    body = strip_references(raw_text or "")

    repo_urls = sorted(
        {
            m.group(0).rstrip(".,;:)")
            for m in URL_REPO_RE.finditer(body)
        }
    )[:8]

    if scope != "fulltext":
        combined = f"{clean_title}\n\n{clean_abs}".strip()
        return ParsedPaper(
            title=clean_title,
            abstract=clean_abs,
            body_no_refs=combined,
            own_method_text=combined,
            results_text=combined,
            limitations_text=combined,
            availability_text=combined,
            scope=scope,
            repo_urls=repo_urls,
        )

    buckets = _slice_sections(body)
    # If explicit methods section is short (e.g., Nature puts Methods at the end or
    # uses custom headings like "Simulations" / "Experiments"), enrich with results & body excerpts.
    if buckets["methods"]:
        meth_blob = "\n\n".join(buckets["methods"])
        if len(meth_blob) < 2500:
            n = len(body)
            meth_blob = meth_blob + "\n\n" + body[int(n * 0.15) : int(n * 0.72)]
        own_method = (clean_title + "\n" + clean_abs + "\n\n" + meth_blob)[:32_000]
    else:
        n = len(body)
        own_method = (clean_title + "\n" + clean_abs + "\n\n" + body[int(n * 0.12) : int(n * 0.72)])[:32_000]

    if buckets["results"]:
        res_blob = "\n\n".join(buckets["results"])
        if len(res_blob) < 2500:
            res_blob = res_blob + "\n\n" + body[int(len(body) * 0.25) : int(len(body) * 0.85)]
        results_text = res_blob[:24_000]
    else:
        # Note: Nature-format papers put Results BEFORE Methods! Scan [15%, 90%] so Nature results are never missed.
        results_text = body[int(len(body) * 0.15) : int(len(body) * 0.90)][:24_000]

    limitations_text = extract_limitations_window(body, buckets["limitations"])
    availability_text = extract_availability_window(body, buckets["availability"])

    return ParsedPaper(
        title=clean_title,
        abstract=clean_abs,
        body_no_refs=body,
        own_method_text=own_method,
        results_text=results_text,
        limitations_text=limitations_text,
        availability_text=availability_text,
        scope=scope,
        repo_urls=repo_urls,
    )


def find_snippet(text: str, pattern: str | re.Pattern[str], window: int = 110) -> str | None:
    if not text:
        return None
    m = re.search(pattern, text, re.I) if isinstance(pattern, str) else pattern.search(text)
    if not m:
        return None
    start = max(0, m.start() - window // 2)
    end = min(len(text), m.end() + window)
    snippet = re.sub(r"\s+", " ", text[start:end]).strip()
    return snippet[:220]
