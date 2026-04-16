"""Edit clustering — pure statistics, no LLM.

``cyrenza.learning.edit_clustering`` is the shared utility used by
Tranche 8 Loop B's refinement pipeline: edits → clusters →
TF-IDF sub-clustering → candidate ``tenant_prompt_overrides`` rows.
"""

from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
import pytest_asyncio

from cyrenza import models as _models  # noqa: F401


class TestClassifyEdit:
    def test_additions_pattern(self):
        from cyrenza.learning import classify_edit

        assert classify_edit({"chars_added": 300, "chars_removed": 50, "net_change": 250}) == "additions"

    def test_deletions_pattern(self):
        from cyrenza.learning import classify_edit

        assert classify_edit({"chars_added": 10, "chars_removed": 400, "net_change": -390}) == "deletions"

    def test_reformatting_pattern(self):
        from cyrenza.learning import classify_edit

        # Both sides heavy, near-zero net — wholesale rewrite.
        assert classify_edit({"chars_added": 300, "chars_removed": 280, "net_change": 20}) == "reformatting"

    def test_minor_ignored(self):
        from cyrenza.learning import classify_edit

        assert classify_edit({"chars_added": 20, "chars_removed": 15, "net_change": 5}) == "minor"

    def test_empty_or_malformed_returns_minor(self):
        from cyrenza.learning import classify_edit

        assert classify_edit(None) == "minor"
        assert classify_edit({}) == "minor"
        assert classify_edit({"chars_added": "oops"}) == "minor"


class TestClusterDriver:
    @pytest.mark.asyncio
    async def test_requires_minimum_cluster_count(self, db_session):
        from cyrenza.learning import run_edit_clustering
        from cyrenza.models import WorkflowOutputEditRow

        # Seed 4 "additions" edits — below min_cluster=5
        for _ in range(4):
            db_session.add(WorkflowOutputEditRow(
                tenant_id="t1",
                workflow_id="wf-1",
                run_id=str(uuid.uuid4()),
                message_id=str(uuid.uuid4()),
                edited_by="u1",
                original_length=1000,
                edited_length=1300,
                diff_summary={"chars_added": 300, "chars_removed": 0, "net_change": 300},
            ))
        await db_session.commit()

        clusters = await run_edit_clustering("t1", db_session)
        assert len(clusters) == 0

    @pytest.mark.asyncio
    async def test_cluster_forms_at_threshold(self, db_session):
        from cyrenza.learning import run_edit_clustering
        from cyrenza.models import WorkflowOutputEditRow

        for _ in range(7):
            db_session.add(WorkflowOutputEditRow(
                tenant_id="t1",
                workflow_id="wf-1",
                run_id=str(uuid.uuid4()),
                message_id=str(uuid.uuid4()),
                edited_by="u1",
                original_length=1000,
                edited_length=1300,
                diff_summary={"chars_added": 300, "chars_removed": 0, "net_change": 300},
            ))
        await db_session.commit()

        clusters = await run_edit_clustering("t1", db_session)
        assert len(clusters) == 1
        assert clusters[0].edit_type == "additions"
        assert clusters[0].count == 7
        assert clusters[0].workflow_id == "wf-1"

    @pytest.mark.asyncio
    async def test_separate_clusters_per_workflow_and_type(self, db_session):
        from cyrenza.learning import run_edit_clustering
        from cyrenza.models import WorkflowOutputEditRow

        # Workflow 1: 5 additions
        for _ in range(5):
            db_session.add(WorkflowOutputEditRow(
                tenant_id="t1", workflow_id="wf-1",
                run_id=str(uuid.uuid4()), message_id=str(uuid.uuid4()),
                edited_by="u1",
                original_length=1000, edited_length=1300,
                diff_summary={"chars_added": 300, "chars_removed": 0, "net_change": 300},
            ))
        # Workflow 2: 6 deletions
        for _ in range(6):
            db_session.add(WorkflowOutputEditRow(
                tenant_id="t1", workflow_id="wf-2",
                run_id=str(uuid.uuid4()), message_id=str(uuid.uuid4()),
                edited_by="u1",
                original_length=1000, edited_length=500,
                diff_summary={"chars_added": 0, "chars_removed": 500, "net_change": -500},
            ))
        # Noise: minor edits that shouldn't form a cluster.
        for _ in range(10):
            db_session.add(WorkflowOutputEditRow(
                tenant_id="t1", workflow_id="wf-1",
                run_id=str(uuid.uuid4()), message_id=str(uuid.uuid4()),
                edited_by="u1",
                original_length=1000, edited_length=1005,
                diff_summary={"chars_added": 5, "chars_removed": 0, "net_change": 5},
            ))
        await db_session.commit()

        clusters = await run_edit_clustering("t1", db_session)
        types = {(c.workflow_id, c.edit_type) for c in clusters}
        assert ("wf-1", "additions") in types
        assert ("wf-2", "deletions") in types
        # Minor edits don't produce a cluster.
        assert len(clusters) == 2
