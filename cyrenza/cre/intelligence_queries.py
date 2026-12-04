"""Typed row composition queries for customer-facing Firm Intelligence."""
from __future__ import annotations


async def fetch_deal_precedent_rows(session, statement):
    """Return final-decision, Deal, Property, and package row tuples."""
    return list((await session.execute(statement)).all())


async def fetch_performance_learning_rows(session, statement):
    """Return performance-period, Property, Work, and Deal row tuples."""
    return list((await session.execute(statement)).all())
