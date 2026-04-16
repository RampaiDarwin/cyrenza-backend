"""
Multilingual routing tests.

OpenAI text-embedding-3-small handles cross-lingual similarity well,
so semantically equivalent queries in Spanish, French, German, or
Portuguese should route to the same INDUSTRY as their English
counterparts.

We assert industry (not exact agent) because the cross-lingual signal
is strong enough for industry-level routing but may be less precise at
the agent level — picking between contract-review and contract-tracking
for "revise este contrato" is a coin flip we can't make the suite
depend on.

Auto-skip when embeddings aren't available.
"""
from __future__ import annotations

import pytest


pytestmark = pytest.mark.asyncio


# (query, expected_industry, label)
MULTILINGUAL_QUERIES = [
    # Spanish
    ("Revisa este contrato de préstamo hipotecario", "legal", "es contract"),
    ("Construye un modelo DCF para esta empresa SaaS", "finance", "es DCF"),
    ("Analiza este reclamo de seguro por fraude", "insurance", "es insurance fraud"),
    ("Valora este edificio de oficinas comerciales", "commercial_real_estate", "es CRE"),
    ("Evalúa esta casa de tres dormitorios", "residential_real_estate", "es residential"),
    ("Diseña una campaña de marketing para B2B SaaS", "marketing", "es marketing"),
    # French
    ("Examinez ce contrat de non-divulgation", "legal", "fr NDA"),
    ("Construisez un modèle financier pour une startup", "finance", "fr model"),
    ("Évaluez ce bâtiment commercial à 4,5% cap rate", "commercial_real_estate", "fr CRE"),
    ("Élaborez une stratégie d'entrée sur le marché asiatique", "consulting", "fr strategy"),
    # German
    ("Überprüfen Sie diesen Vertrag auf ungewöhnliche Klauseln", "legal", "de contract"),
    ("Erstellen Sie ein DCF-Modell für ein Softwareunternehmen", "finance", "de DCF"),
    ("Bewerten Sie dieses Bürogebäude im Zentrum", "commercial_real_estate", "de office"),
    # Portuguese
    ("Revisão deste contrato de prestação de serviços", "legal", "pt contract"),
    ("Análise de crédito para este tomador corporativo", "finance", "pt credit"),
    ("Avalie esta propriedade residencial de três quartos", "residential_real_estate", "pt residential"),
]


@pytest.mark.parametrize(
    "query,expected_industry,label",
    MULTILINGUAL_QUERIES,
    ids=[t[2] for t in MULTILINGUAL_QUERIES],
)
async def test_multilingual_routing_hits_correct_industry(
    query,
    expected_industry,
    label,
    real_agent_registry_with_embeddings,
    permissive_tenant_context,
):
    """
    Assert that a non-English semantic equivalent routes to the correct
    industry. Agent-level precision is not required.
    """
    from cyrenza.agents.router import route_to_agent

    agent, decision = await route_to_agent(
        query,
        real_agent_registry_with_embeddings,
        tenant_ctx=permissive_tenant_context,
    )

    assert agent.industry == expected_industry, (
        f"{label}: {query!r} routed to {agent.agent_id} "
        f"(industry={agent.industry!r}) but expected industry "
        f"{expected_industry!r}. source={decision.source} "
        f"confidence={decision.confidence:.3f}"
    )
