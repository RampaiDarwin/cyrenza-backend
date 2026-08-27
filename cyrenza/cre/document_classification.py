"""Deterministic CRE document classification with explicit uncertainty."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from cyrenza.cre.taxonomy import DOCUMENT_KINDS


@dataclass(frozen=True)
class DocumentKindPrediction:
    document_kind: str
    confidence: float
    signals: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_kind": self.document_kind,
            "confidence": round(self.confidence, 4),
            "signals": list(self.signals),
        }


_KIND_SIGNALS: dict[str, tuple[str, ...]] = {
    "offering_memorandum": (
        "offering memorandum", "offer memorandum", "investment offering",
        "confidential offering", r"\bom\b",
    ),
    "rent_roll": (
        "rent roll", "tenant schedule", "lease schedule", "monthly base rent",
        "monthly rental", "lease expiry",
    ),
    "operating_statement": (
        "operating statement", "trailing twelve", "trailing 12",
        r"\bt ?12\b", "profit and loss", r"\bp&l\b",
    ),
    "operating_metrics": ("operating metrics", "property performance", "str report", "performance report"),
    "unit_mix": ("unit mix", "floorplan mix", "unit type"),
    "lease_amendment": ("lease amendment", "amendment to lease", "first amendment", "second amendment", "third amendment"),
    "lease_proposal": ("lease proposal", "leasing proposal", "proposal to lease"),
    "heads_of_terms": ("heads of terms", "head of terms", "letter of intent", "non binding terms"),
    "lease": ("lease agreement", "agreement of lease", "commercial lease", "landlord and tenant"),
    "tax_statement": ("property tax statement", "tax bill", "assessment notice", "assessed value"),
    "insurance": ("certificate of insurance", "insurance policy", "coverage limit", "policy number"),
    "appraisal": ("appraisal report", "valuation report", "market value", "appraised value"),
    "environmental": ("phase i environmental", "phase 1 environmental", "environmental site assessment", "recognized environmental condition"),
    "property_condition": ("property condition assessment", "property condition report", "physical needs assessment", "immediate repairs"),
    "title": ("title commitment", "title report", "title policy", "schedule b exceptions"),
    "survey": ("alta survey", "land title survey", "boundary survey", "surveyor"),
    "zoning_report": ("zoning report", "zoning compliance", "zoning designation", "permitted use"),
    "purchase_sale_agreement": (
        "purchase and sale agreement", "agreement of purchase and sale",
        "sale and purchase agreement", r"\bpsa\b",
    ),
    "loan_agreement": ("loan agreement", "credit agreement", "mortgage loan agreement", "events of default"),
    "loan_statement": ("loan statement", "payoff statement", "principal balance", "payoff amount"),
    "lender_term_sheet": ("lender term sheet", "debt term sheet", "financing term sheet", "loan terms"),
    "borrower_financials": ("borrower financial statement", "sponsor financial statement", "personal financial statement", "net worth"),
    "default_notice": ("notice of default", "default notice", "demand for payment", "cure deadline"),
    "covenant_compliance": ("compliance certificate", "covenant compliance", "debt service coverage covenant", "covenant test"),
    "modification_proposal": ("loan modification", "modification proposal", "forbearance proposal", "workout proposal"),
    "construction_budget": ("construction budget", "development budget", "cost to complete", "approved changes"),
    "development_programme": ("development programme", "development program", "construction schedule", "project schedule", "milestone"),
    "draw_report": ("draw report", "draw request", "payment application", "remaining commitment"),
    "leasing_report": ("leasing report", "absorption report", "leasing velocity", "monthly absorption"),
    "capital_plan": ("capital plan", "capex plan", "capital expenditure plan", "replacement reserve"),
    "sale_bids": ("sale bid", "bid comparison", "best and final", "bidder", "gross price"),
    "broker_correspondence": (
        "broker correspondence", "broker email", "broker", "email thread",
    ),
    "other": (),
}

_STRUCTURAL_CUES: dict[str, tuple[tuple[str, ...], ...]] = {
    "rent_roll": (("tenant", "suite", "rent"), ("tenant", "lease expiry")),
    "operating_statement": (
        ("revenue", "operating expenses", "net operating income"),
        ("line item", "actual", "budget"),
    ),
    "lease": (("landlord", "tenant", "premises", "term"),),
    "lease_amendment": (("amendment", "tenant", "full force and effect"),),
    "loan_agreement": (("borrower", "lender", "events of default"),),
    "loan_statement": (("loan number", "principal balance", "statement date"),),
    "lender_term_sheet": (("loan amount", "interest rate", "ltv", "dscr"),),
    "construction_budget": (
        ("original budget", "approved changes", "revised budget"),
    ),
    "draw_report": (("requested", "approved", "funded"),),
    "sale_bids": (("bidder", "gross price", "closing date"),),
    "covenant_compliance": (("covenant", "threshold", "actual"),),
    "broker_correspondence": (("from", "subject"),),
}

if set(_KIND_SIGNALS) != set(DOCUMENT_KINDS):
    raise RuntimeError("Document-classification signals must cover the CRE taxonomy")


def classify_cre_document(
    *,
    filename: str,
    text: str,
    limit: int = 5,
) -> list[DocumentKindPrediction]:
    """Return ranked, explainable predictions without mutating Deal state."""
    filename_text = _normalize(filename)
    content = _normalize(text[:100_000])
    heading = content[:4000]
    scored: list[tuple[float, str, list[str]]] = []
    for kind in DOCUMENT_KINDS:
        if kind == "other":
            continue
        score = 0.0
        signals: list[str] = []
        for raw_signal in _KIND_SIGNALS[kind]:
            pattern = raw_signal if "\\b" in raw_signal else re.escape(raw_signal)
            if re.search(pattern, filename_text):
                score += 4.0
                signals.append(f"filename:{raw_signal}")
            if re.search(pattern, heading):
                score += 3.0
                signals.append(f"heading:{raw_signal}")
            elif re.search(pattern, content):
                score += 1.0
                signals.append(f"content:{raw_signal}")
        for cue_group in _STRUCTURAL_CUES.get(kind, ()):
            if all(re.search(rf"\b{re.escape(cue)}\b", content) for cue in cue_group):
                score += 3.5
                signals.append("structure:" + "+".join(cue_group))
        if score:
            scored.append((score, kind, signals))
    if not scored:
        return [DocumentKindPrediction("other", 0.25, ("no_governed_signal",))]
    scored.sort(key=lambda item: (-item[0], DOCUMENT_KINDS.index(item[1])))
    top_score = scored[0][0]
    predictions = []
    for score, kind, signals in scored[:max(1, limit)]:
        relative = score / max(top_score, 1)
        absolute = score / (score + 2.5)
        confidence = min(0.99, 0.35 + absolute * 0.5 + relative * 0.12)
        predictions.append(DocumentKindPrediction(
            kind,
            confidence,
            tuple(dict.fromkeys(signals))[:8],
        ))
    return predictions


def classification_requires_confirmation(
    predictions: list[DocumentKindPrediction],
    *,
    declared_document_kind: str | None,
) -> bool:
    if not predictions:
        return True
    top = predictions[0]
    runner_up = predictions[1].confidence if len(predictions) > 1 else 0.0
    if top.document_kind == "other" or top.confidence < 0.82:
        return True
    if top.confidence - runner_up < 0.08:
        return True
    return bool(
        declared_document_kind
        and declared_document_kind != "other"
        and declared_document_kind != top.document_kind
    )


def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9&]+", " ", value.lower()).strip()


__all__ = [
    "DocumentKindPrediction",
    "classification_requires_confirmation",
    "classify_cre_document",
]
