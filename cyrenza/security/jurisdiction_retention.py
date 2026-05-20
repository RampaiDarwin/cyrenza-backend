"""Per-jurisdiction data retention + right-to-erasure framework.

Phase 8 Extension Wave 6.8 + 6.9.

Cyrenza's existing GDPR implementation (``data_export.py`` Article 20
+ ``data_purge.py`` Article 17) is functionally complete: it
exports everything a user owns, deletes it on request, and cascades
through Postgres + Weaviate. Every other major data-protection
framework (LGPD, DPDPA, PIPL, POPIA, PIPEDA, Australia Privacy Act,
UK Data Protection Act) requires the SAME mechanical behaviour —
they differ in:

  * **Legal basis label** — the audit trail must name which law was
    invoked ("Article 17 GDPR" vs "Article 18 LGPD" vs "Section 19
    PIPL").
  * **Retention defaults** — some jurisdictions have shorter mandatory
    retention (e.g. POPIA defaults to 3 years for some categories;
    PIPL requires localisation of certain personal information).
  * **Response timeline** — GDPR is 30 days; LGPD is 15 days; PIPL
    is 30 days; POPIA is "reasonable time".
  * **Notification requirements** — some jurisdictions require the
    data controller to notify other recipients of the data; some
    don't.

This module provides:

  1. :data:`JURISDICTION_PROFILES` — per-ISO-3166 mapping of
     supported jurisdictions to their framework metadata.
  2. :func:`resolve_jurisdiction` — ``TenantRow.data_residency_zone``
     + ``preferred_jurisdictions`` → jurisdiction profile.
  3. :func:`legal_basis_for` — the right-text label to stamp on the
     audit log + export metadata.

The actual export / purge cascade does NOT change — the underlying
GDPR-grade implementation satisfies every framework's mechanical
requirement. What changes is the LABEL on the audit trail so a
compliance officer pulling records can prove "this DSAR was handled
under Article 18 LGPD" / "this erasure was processed under Section
19 PIPL".
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class JurisdictionProfile:
    """Compliance metadata for one jurisdiction's data-protection law."""

    jurisdiction: str  # ISO 3166-1 alpha-2 code
    framework_name: str  # short name ("GDPR", "LGPD", ...)
    framework_full_name: str  # full citation
    erasure_article: str  # citation for right-to-erasure
    portability_article: str  # citation for data portability
    response_days: int  # statutory response timeline
    default_retention_days: int  # default retention for activity logs
    notify_recipients_required: bool
    supervisory_authority: str  # the regulator name
    supervisory_authority_url: str


# Canonical jurisdiction set. Order = priority for resolution when
# a tenant has multiple preferred_jurisdictions.
JURISDICTION_PROFILES: dict[str, JurisdictionProfile] = {
    # European Economic Area — GDPR baseline
    "EU": JurisdictionProfile(
        jurisdiction="EU",
        framework_name="GDPR",
        framework_full_name="General Data Protection Regulation (Regulation (EU) 2016/679)",
        erasure_article="Article 17 GDPR (right to erasure)",
        portability_article="Article 20 GDPR (right to data portability)",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority="European Data Protection Board (member-state DPA)",
        supervisory_authority_url="https://edpb.europa.eu",
    ),
    # Germany — GDPR + BDSG (Federal Data Protection Act)
    # Phase 8 Extension Wave 8 — first per-country EU profile.
    # Reviewers + agents that ship a DE PRINCIPLES section apply
    # German civil + commercial law: Aktiengesetz (AktG), GmbHG,
    # BGB, HGB, KartG, KWG, WpHG, BörsG, VAG, plus BaFin / BAFA /
    # BKartA regulators.
    "DE": JurisdictionProfile(
        jurisdiction="DE",
        framework_name="GDPR + BDSG",
        framework_full_name=("GDPR (EU) 2016/679 as supplemented by Bundesdatenschutzgesetz (BDSG) 2018"),
        erasure_article="Article 17 GDPR + § 35 BDSG (right to erasure)",
        portability_article="Article 20 GDPR + § 36 BDSG",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority=(
            "Federal Commissioner for Data Protection and Freedom of "
            "Information (BfDI) + state DPAs (Landesdatenschutzbeauftragte)"
        ),
        supervisory_authority_url="https://www.bfdi.bund.de",
    ),
    # France — GDPR + Loi Informatique et Libertés
    "FR": JurisdictionProfile(
        jurisdiction="FR",
        framework_name="GDPR + LIL",
        framework_full_name=(
            "GDPR (EU) 2016/679 as supplemented by Loi Informatique et "
            "Libertés (Loi n° 78-17 du 6 janvier 1978, as amended)"
        ),
        erasure_article="Article 17 GDPR + Art. 51 LIL (droit à l'effacement)",
        portability_article="Article 20 GDPR + Art. 55 LIL",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority=("Commission nationale de l'informatique et des libertés (CNIL)"),
        supervisory_authority_url="https://www.cnil.fr",
    ),
    # Spain — GDPR + LOPDGDD
    "ES": JurisdictionProfile(
        jurisdiction="ES",
        framework_name="GDPR + LOPDGDD",
        framework_full_name=(
            "GDPR (EU) 2016/679 as supplemented by Ley Orgánica 3/2018 de "
            "Protección de Datos Personales y garantía de los derechos "
            "digitales (LOPDGDD)"
        ),
        erasure_article="Article 17 GDPR + Art. 15 LOPDGDD (derecho de supresión)",
        portability_article="Article 20 GDPR + Art. 17 LOPDGDD",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority="Agencia Española de Protección de Datos (AEPD)",
        supervisory_authority_url="https://www.aepd.es",
    ),
    # Italy — GDPR + Codice Privacy
    "IT": JurisdictionProfile(
        jurisdiction="IT",
        framework_name="GDPR + Codice Privacy",
        framework_full_name=(
            "GDPR (EU) 2016/679 as supplemented by Decreto Legislativo 30 "
            "giugno 2003, n. 196 (Codice in materia di protezione dei dati "
            "personali) as amended by D.Lgs. 101/2018"
        ),
        erasure_article="Article 17 GDPR + Art. 17 Codice (diritto alla cancellazione)",
        portability_article="Article 20 GDPR + Art. 20 Codice",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority=("Garante per la protezione dei dati personali (Garante)"),
        supervisory_authority_url="https://www.garanteprivacy.it",
    ),
    # Netherlands — GDPR + UAVG
    "NL": JurisdictionProfile(
        jurisdiction="NL",
        framework_name="GDPR + UAVG",
        framework_full_name=("GDPR (EU) 2016/679 as supplemented by Uitvoeringswet AVG (UAVG)"),
        erasure_article="Article 17 GDPR + Art. 31 UAVG (recht op vergetelheid)",
        portability_article="Article 20 GDPR + Art. 32 UAVG",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority="Autoriteit Persoonsgegevens (AP)",
        supervisory_authority_url="https://autoriteitpersoonsgegevens.nl",
    ),
    # Republic of Ireland — GDPR + Data Protection Act 2018
    "IE": JurisdictionProfile(
        jurisdiction="IE",
        framework_name="GDPR + DPA 2018 (Ireland)",
        framework_full_name=("GDPR (EU) 2016/679 as supplemented by Data Protection Act 2018 (Ireland)"),
        erasure_article="Article 17 GDPR + s.131 DPA 2018",
        portability_article="Article 20 GDPR + s.130 DPA 2018",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority="Data Protection Commission (DPC)",
        supervisory_authority_url="https://www.dataprotection.ie",
    ),
    # United Kingdom — UK GDPR (post-Brexit) + Data Protection Act 2018
    "UK": JurisdictionProfile(
        jurisdiction="UK",
        framework_name="UK GDPR + DPA 2018",
        framework_full_name="UK GDPR + Data Protection Act 2018",
        erasure_article="Article 17 UK GDPR (right to erasure)",
        portability_article="Article 20 UK GDPR (right to data portability)",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority="Information Commissioner's Office (ICO)",
        supervisory_authority_url="https://ico.org.uk",
    ),
    # Brazil — LGPD
    "BR": JurisdictionProfile(
        jurisdiction="BR",
        framework_name="LGPD",
        framework_full_name="Lei Geral de Proteção de Dados (Law 13.709/2018)",
        erasure_article="Article 18 LGPD (right to deletion)",
        portability_article="Article 18 LGPD (data portability)",
        response_days=15,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority="Autoridade Nacional de Proteção de Dados (ANPD)",
        supervisory_authority_url="https://www.gov.br/anpd",
    ),
    # India — DPDPA 2023
    "IN": JurisdictionProfile(
        jurisdiction="IN",
        framework_name="DPDPA",
        framework_full_name="Digital Personal Data Protection Act, 2023",
        erasure_article="Section 12 DPDPA (right to erasure)",
        portability_article="Section 11 DPDPA (right to access)",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=False,
        supervisory_authority="Data Protection Board of India",
        supervisory_authority_url="https://www.meity.gov.in",
    ),
    # China — PIPL (note: localisation requirements)
    "CN": JurisdictionProfile(
        jurisdiction="CN",
        framework_name="PIPL",
        framework_full_name="Personal Information Protection Law (2021)",
        erasure_article="Article 47 PIPL (right to deletion)",
        portability_article="Article 45 PIPL (right to data portability)",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority="Cyberspace Administration of China (CAC)",
        supervisory_authority_url="https://www.cac.gov.cn",
    ),
    # South Africa — POPIA
    "ZA": JurisdictionProfile(
        jurisdiction="ZA",
        framework_name="POPIA",
        framework_full_name="Protection of Personal Information Act, 2013",
        erasure_article="Section 24 POPIA (correction or deletion of personal information)",
        portability_article="Section 23 POPIA (access to personal information)",
        response_days=30,
        default_retention_days=1095,  # 3 years default
        notify_recipients_required=False,
        supervisory_authority="Information Regulator (South Africa)",
        supervisory_authority_url="https://inforegulator.org.za",
    ),
    # Australia — Privacy Act 1988 (APPs)
    "AU": JurisdictionProfile(
        jurisdiction="AU",
        framework_name="Privacy Act 1988 (APPs)",
        framework_full_name="Privacy Act 1988 (Australian Privacy Principles)",
        erasure_article="APP 13 (correction of personal information)",
        portability_article="APP 12 (access to personal information)",
        response_days=30,
        default_retention_days=2555,  # 7 years default for record-keeping
        notify_recipients_required=False,
        supervisory_authority="Office of the Australian Information Commissioner (OAIC)",
        supervisory_authority_url="https://www.oaic.gov.au",
    ),
    # Canada — PIPEDA
    "CA": JurisdictionProfile(
        jurisdiction="CA",
        framework_name="PIPEDA",
        framework_full_name="Personal Information Protection and Electronic Documents Act",
        erasure_article="Principle 9 (PIPEDA Schedule 1) (challenging compliance)",
        portability_article="Principle 9 (PIPEDA Schedule 1) (individual access)",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=False,
        supervisory_authority="Office of the Privacy Commissioner of Canada (OPC)",
        supervisory_authority_url="https://www.priv.gc.ca",
    ),
    # United States — sectoral (HIPAA / GLBA / state CCPA-CPRA)
    # No federal omnibus; default to CCPA/CPRA shape for California-
    # tenant requests. Other state laws (Virginia VCDPA, Colorado CPA,
    # Connecticut CTDPA) are functionally equivalent.
    "US": JurisdictionProfile(
        jurisdiction="US",
        framework_name="CCPA/CPRA",
        framework_full_name="California Consumer Privacy Act (as amended by CPRA)",
        erasure_article="Cal. Civ. Code § 1798.105 (right to deletion)",
        portability_article="Cal. Civ. Code § 1798.110 + 1798.115 (right to access)",
        response_days=45,
        default_retention_days=365,
        notify_recipients_required=False,
        supervisory_authority="California Privacy Protection Agency (CPPA)",
        supervisory_authority_url="https://cppa.ca.gov",
    ),
    # Singapore — PDPA
    "SG": JurisdictionProfile(
        jurisdiction="SG",
        framework_name="PDPA",
        framework_full_name="Personal Data Protection Act 2012",
        erasure_article="Section 22 PDPA (correction of personal data)",
        portability_article="Section 21 PDPA (access to personal data)",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=False,
        supervisory_authority="Personal Data Protection Commission (PDPC)",
        supervisory_authority_url="https://www.pdpc.gov.sg",
    ),
    # Switzerland — FADP (revised 2023)
    "CH": JurisdictionProfile(
        jurisdiction="CH",
        framework_name="FADP",
        framework_full_name="Federal Act on Data Protection (revised 2023)",
        erasure_article="Article 32 FADP (right to deletion)",
        portability_article="Article 28 FADP (right to data portability)",
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,
        supervisory_authority="Federal Data Protection and Information Commissioner (FDPIC)",
        supervisory_authority_url="https://www.edoeb.admin.ch",
    ),
    # Hong Kong — PDPO (Personal Data Privacy Ordinance Cap. 486)
    # Phase 8 Extension Wave 9 — Hong Kong is a SAR with One Country
    # Two Systems framework; legally distinct from mainland China PIPL.
    # Reviewers + agents that ship an HK section apply Hong Kong common-
    # law: Companies Ordinance (Cap. 622), Securities and Futures
    # Ordinance (Cap. 571), HKEX Listing Rules, Code on Takeovers and
    # Mergers, plus SFC / HKMA / Insurance Authority regulators.
    "HK": JurisdictionProfile(
        jurisdiction="HK",
        framework_name="PDPO",
        framework_full_name=(
            "Personal Data Privacy Ordinance (Cap. 486) as amended by "
            "Personal Data (Privacy) (Amendment) Ordinance 2021 "
            "(introducing Section 64 anti-doxxing offences)"
        ),
        erasure_article=("Data Protection Principle 2(2) (retention limitation) + PDPO s.26 (data correction)"),
        portability_article="PDPO s.18 + Data Access Request (DAR) framework",
        response_days=40,  # PDPO data-access-request statutory window
        default_retention_days=365,
        notify_recipients_required=False,
        supervisory_authority=("Office of the Privacy Commissioner for Personal Data, Hong Kong (PCPD)"),
        supervisory_authority_url="https://www.pcpd.org.hk",
    ),
    # Japan — APPI (Act on the Protection of Personal Information)
    # Phase 8 Extension Wave 9 — Japan has its own civil-law tradition
    # heavily influenced by German law. Reviewers + agents that ship a
    # JP section apply: Companies Act 2005 (Kaisha-hou); Financial
    # Instruments and Exchange Act 2006 (FIEA — Kin-shou-hou); Civil
    # Code (Minpou); Act on the Protection of Personal Information
    # (APPI); plus FSA / METI / JFTC / JPX regulators.
    "JP": JurisdictionProfile(
        jurisdiction="JP",
        framework_name="APPI",
        framework_full_name=(
            "Act on the Protection of Personal Information (Law No. 57 "
            "of 2003, fully amended 2015 + 2020 reforms taking effect 2022)"
        ),
        erasure_article=("Article 30 APPI (request for deletion / cessation of use)"),
        portability_article=(
            "Article 28 APPI (disclosure request) + 2020 amendments extending portability for digital data"
        ),
        response_days=30,
        default_retention_days=365,
        notify_recipients_required=True,  # PPC notification obligation
        supervisory_authority=("Personal Information Protection Commission (PPC)"),
        supervisory_authority_url="https://www.ppc.go.jp",
    ),
}


# Default jurisdiction when a tenant has no preferred_jurisdictions
# set. Preserves historical Cyrenza behaviour for tenants pre-Wave-6.
DEFAULT_JURISDICTION = "US"


def resolve_jurisdiction(
    *,
    data_residency_zone: str | None,
    preferred_jurisdictions: list[str] | None,
) -> JurisdictionProfile:
    """Resolve the applicable jurisdiction profile from tenant fields.

    Resolution order:

      1. ``preferred_jurisdictions[0]`` — when the tenant has named
         their preferred legal framework, that wins.
      2. ``data_residency_zone`` — Cloud Run region prefix maps to
         a jurisdiction (eu-* → EU, uk-* → UK, ap-southeast-1 → SG,
         etc.). Region pinning is a strong signal of which law applies.
      3. ``DEFAULT_JURISDICTION`` (US) when neither is informative.

    The first-in-list ``preferred_jurisdictions`` wins because a
    multi-jurisdictional tenant (e.g. UK office serving EU customers)
    can still pick which framework they want their compliance audits
    to reference.
    """
    if preferred_jurisdictions:
        # Accept "EU:DE" / "UK:England" / "DE" / etc. forms.
        # Phase 8 Extension Wave 8 — when the tag is compound
        # ("EU:DE"), prefer the COUNTRY-LEVEL profile (DE) over the
        # bloc-level (EU) when a country profile exists. This is what
        # routes a German tenant to the DE-specific reviewer content
        # rather than falling through to the EU baseline.
        raw = preferred_jurisdictions[0].strip().upper()
        parts = raw.split(":")
        # Try country-level first (right of colon for "EU:DE")
        if len(parts) >= 2:
            country = parts[1].strip().upper()
            if country in JURISDICTION_PROFILES:
                return JURISDICTION_PROFILES[country]
        # Fall back to bloc-level (left of colon, or whole tag)
        bloc = parts[0].strip().upper()
        if bloc in JURISDICTION_PROFILES:
            return JURISDICTION_PROFILES[bloc]

    if data_residency_zone:
        zone = data_residency_zone.lower()
        if zone.startswith("eu-"):
            return JURISDICTION_PROFILES["EU"]
        if zone.startswith("uk-"):
            return JURISDICTION_PROFILES["UK"]
        if zone.startswith("ap-southeast-1"):
            return JURISDICTION_PROFILES["SG"]
        if zone.startswith("ap-southeast-2"):
            return JURISDICTION_PROFILES["AU"]
        if zone.startswith("ap-east-1"):
            # Hong Kong region — Wave 9 ships HK PDPO profile;
            # operators serving mainland China can override via
            # preferred_jurisdictions=["CN"].
            return JURISDICTION_PROFILES["HK"]
        if zone.startswith("ap-northeast-1"):
            # Tokyo — Wave 9 ships JP APPI profile.
            return JURISDICTION_PROFILES["JP"]
        if zone.startswith("ap-northeast-3"):
            # Osaka — Wave 9 ships JP APPI profile.
            return JURISDICTION_PROFILES["JP"]
        if zone.startswith("sa-east-1"):
            return JURISDICTION_PROFILES["BR"]
        if zone.startswith("af-south-1"):
            return JURISDICTION_PROFILES["ZA"]
        if zone.startswith("ca-"):
            return JURISDICTION_PROFILES["CA"]
        if zone.startswith("ch-"):
            return JURISDICTION_PROFILES["CH"]
        # us-* and any unknown → US default
    return JURISDICTION_PROFILES[DEFAULT_JURISDICTION]


def legal_basis_for(
    action: str,
    profile: JurisdictionProfile,
) -> str:
    """Return the article citation for ``action`` under ``profile``.

    Action one of:
      * ``"erasure"`` → returns the right-to-erasure article
      * ``"portability"`` → returns the right-to-portability article
    Anything else returns the framework's full name as a generic
    citation.
    """
    if action == "erasure":
        return profile.erasure_article
    if action == "portability":
        return profile.portability_article
    return profile.framework_full_name


def supported_jurisdictions() -> list[str]:
    """List of supported jurisdiction codes (sorted)."""
    return sorted(JURISDICTION_PROFILES.keys())


__all__ = [
    "DEFAULT_JURISDICTION",
    "JURISDICTION_PROFILES",
    "JurisdictionProfile",
    "legal_basis_for",
    "resolve_jurisdiction",
    "supported_jurisdictions",
]
