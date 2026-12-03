"""Observe a live-model financing or operating assignment on an isolated database.

No tool choices, columns, cell answers or recommendation are supplied to the
Assistant. The generated evidence and independent arithmetic truth are kept
separate. This is a diagnostic, not a permissioned/customer readiness claim.
It uses the production pipeline and supervised Tabular workers, not HTTP,
upload quarantine, hosted identity or a process-restart simulation.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import tempfile
import time
import uuid
from pathlib import Path


def configure(database: str, output_directory: Path | None = None) -> Path:
    from sqlalchemy.engine import make_url

    from scripts.run_local import load_repository_environment

    if not database.startswith('cyrenza_') or '_test_' not in database:
        raise ValueError('An explicitly named cyrenza_*_test_* database is required')
    load_repository_environment()
    for key in ('DATABASE_URL', 'WORKER_DATABASE_URL', 'IDENTITY_DATABASE_URL', 'PLATFORM_DATABASE_URL', 'MIGRATION_DATABASE_URL'):
        url = make_url(os.environ[key])
        if url.host not in {'localhost', '127.0.0.1'}:
            raise ValueError('Only an existing local test database may be used')
        os.environ[key] = url.set(database=database).render_as_string(hide_password=False)
    # Existing disposable tests use a restricted test worker, not the ordinary
    # development roles (which deliberately cannot enter this database).
    # Never widen their grants or fall back to owner credentials for production.
    administrator = os.environ.get('CYRENZA_TEST_DB_URL')
    worker = os.environ.get('CYRENZA_WORKER_TEST_DB_URL')
    if administrator or worker:
        if not administrator or not worker:
            raise ValueError('Both explicit disposable administrator and worker URLs are required')
        owner_target, worker_target = make_url(administrator), make_url(worker)
        if (not owner_target.drivername.startswith('postgresql') or not worker_target.drivername.startswith('postgresql')
                or owner_target.host not in {'localhost', '127.0.0.1'}
                or (owner_target.host, owner_target.port, owner_target.database)
                    != (worker_target.host, worker_target.port, worker_target.database)
                or owner_target.database != database or owner_target.username == worker_target.username):
            raise ValueError('Diagnostic roles must target this exact local disposable database')
        for key in ('DATABASE_URL', 'WORKER_DATABASE_URL', 'IDENTITY_DATABASE_URL', 'PLATFORM_DATABASE_URL'):
            os.environ[key] = worker
        os.environ['MIGRATION_DATABASE_URL'] = administrator
    if output_directory is not None:
        output_directory.mkdir(parents=True, exist_ok=True)
    storage = Path(tempfile.mkdtemp(prefix='cyrenza-lender-evaluation-', dir=output_directory)).resolve()
    os.environ['STORAGE_BACKEND'] = 'local'
    os.environ['LOCAL_STORAGE_PATH'] = str(storage)
    return storage


async def evaluate(args, storage: Path) -> dict:
    from sqlalchemy import select, text
    from sqlalchemy.ext.asyncio import create_async_engine

    from cyrenza.agents.registry import AgentRegistry
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.cre.document_structure import create_or_replace_structure
    from cyrenza.db import close_db, close_redis, get_session_factory, init_db, init_redis, set_current_tenant
    from cyrenza.llm import providers
    from cyrenza.models import (
        ArtifactRow,
        ChatRequest,
        CollectionRow,
        DealRow,
        MessageRow,
        TabularCellRow,
        TabularColumnRow,
        TabularRunRow,
        TabularSubjectRow,
        TabularTableRow,
        UserRow,
        VaultFileRow,
        WorkspaceRow,
    )
    from cyrenza.observability.task_manager import TASK_MANAGER, shutdown_task_manager
    from cyrenza.pipeline.public_stream import project_public_stream
    from cyrenza.pipeline.stream import run_pipeline
    from cyrenza.vault.storage import store_artifact

    suffix = uuid.uuid4().hex[:16]
    tenant, user, workspace, conversation = (f'{prefix}-{suffix}' for prefix in ('eval', 'user', 'account', 'conversation'))
    resumed = json.loads(args.resume_observation.read_text()) if args.resume_observation else None
    case = args.case
    if resumed and resumed.get('case', 'complete') != case:
        raise ValueError('The revision must retain the original diagnostic case')
    variant = resumed.get("variant", "standard") if resumed else args.variant
    collection_id = resumed.get("collection_id") if resumed else f"collection-{suffix}" if args.collection else None
    if args.new_conversation and (not resumed or not collection_id):
        raise ValueError("A new-conversation revision requires a prior Collection observation")
    if resumed:
        if resumed['database'] != args.database or resumed.get('source_kind') != 'generated' or not resumed['tenant_id'].startswith('eval-'):
            raise ValueError('Only this controlled isolated assignment observation may be resumed')
        tenant, conversation = resumed['tenant_id'], resumed['conversation_id']
        suffix = tenant.removeprefix('eval-')
        user, workspace = f'user-{suffix}', f'account-{suffix}'
        previous_hashes = {doc['id']: hashlib.sha256(Path(doc['path']).read_bytes()).hexdigest()
                           for doc in resumed['documents']}
        if args.new_conversation:
            conversation = f"conversation-revision-{uuid.uuid4().hex[:12]}"
    report = {'schema_version': 'lender-assignment-observation-v1', 'source_kind': 'generated', 'case': case,
              'variant': variant,
              'tenant_id': tenant, 'conversation_id': conversation, 'database': args.database,
              'collection_id': collection_id, 'source_selection': 'collection' if collection_id else 'attachments',
              'production_ready': False, 'sources': [], 'provider_calls': [], 'events': []}
    started = time.monotonic()
    # Instrument actual configured transports. Never replace model responses or
    # inject the expected answer into the model's prompt or capability results.
    for provider_name in ('anthropic', 'openai', 'google'):
        provider = providers.get_provider(provider_name)
        original = provider.stream

        async def measured(*, _original=original, _name=provider_name, **kwargs):
            if len(report['provider_calls']) >= args.max_provider_calls:
                from cyrenza.llm.usage import ProviderBudgetExceededError

                report['provider_call_budget_exhausted'] = True
                # This is an intentional diagnostic spending stop, not a
                # provider outage that permits retries/fallback/circuit damage.
                raise ProviderBudgetExceededError('Controlled evaluation provider-call budget exhausted')
            entry = {'provider': _name, 'model': kwargs['model'].model_id, 'state': 'started'}
            report['provider_calls'].append(entry)
            call_started = time.monotonic()
            visible = []
            try:
                async for event in _original(**kwargs):
                    if isinstance(event, providers.BlockDelta) and event.delta_type == 'text_delta':
                        visible.append(event.text)
                    if isinstance(event, providers.MessageEnd):
                        entry.update(state='completed', input_tokens=event.input_tokens,
                                     output_tokens=event.output_tokens, usage_reported=event.usage_reported,
                                     cache_read_tokens=event.cache_read_tokens, cache_write_tokens=event.cache_write_tokens)
                    yield event
            finally:
                entry['seconds'] = round(time.monotonic() - call_started, 3)
                entry['visible_response'] = ''.join(visible)
        provider.stream = measured

    await init_db()
    redis = await init_redis()
    registry = AgentRegistry('cyrenza/agents/definitions')
    registry.load()
    admin = create_async_engine(os.environ['MIGRATION_DATABASE_URL'])
    try:
        async with get_session_factory()() as verification:
            role = (await verification.execute(text(
                'SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user'))).one()
            if role.rolsuper or role.rolbypassrls:
                raise ValueError('Actual assignment execution requires a non-bypass runtime role')
        if not resumed:
            async with admin.begin() as db:
                await db.execute(text("SELECT set_config('app.current_tenant_id', :tenant, true)"), {'tenant': tenant})
                await db.execute(text("INSERT INTO tenants (id,name,slug,plan,is_active,settings) VALUES (:id,'Controlled lender evaluation',:id,'enterprise',true,'{}')"), {'id': tenant})
        set_current_tenant(tenant)
        factory = get_session_factory()
        file_ids = []
        async with factory() as db:
            if not resumed:
                db.add(UserRow(id=user, tenant_id=tenant, email=f'{user}@example.test', role='user', status='active'))
                await db.flush()
                db.add(WorkspaceRow(id=workspace, tenant_id=tenant, owner_id=user, name='Controlled private account', slug=workspace, is_personal=True))
                await db.flush()
                if collection_id:
                    db.add(CollectionRow(id=collection_id, tenant_id=tenant, workspace_id=workspace,
                        owner_id=user, name="September operating results" if case == 'operating' else "Northbank lender analysis"))
                    await db.flush()
            else:
                assert (await db.get(WorkspaceRow, workspace)).owner_id == user
            source_names = (() if case == 'question' else
                            ('actuals',) if case == 'operating' and resumed else
                            ('actuals', 'budget') if case == 'operating' else
                            ('alpha',) if resumed else ('alpha', 'beta'))
            for source_name in source_names:
                path = Path('tests/fixtures/lender_assignment') / f'{source_name}.txt'
                data = operating_source_bytes(revised=bool(resumed))[source_name] if case == 'operating' else path.read_bytes()
                if variant == "short_term":
                    data = data.replace(b"Term: 24 months.", b"Term: 12 months.").replace(
                        b"end of month 24.", b"end of month 12.")
                if case == 'missing_fee' and source_name == 'beta':
                    data = data.replace(b'Origination fee: USD 5,000, paid separately by the borrower at closing, not financed.',
                        b'Origination fee: to be confirmed by the lender. No fee waiver has been agreed.')
                file_id = f'{source_name}-{suffix}'
                previous = await db.get(VaultFileRow, file_id) if resumed else None
                if resumed:
                    assert previous is not None and previous.owner_id == user and previous.tenant_id == tenant and previous.is_latest
                    if case != 'operating':
                        data = data.replace(b'USD 20,000,', b'USD 2,500,')
                    file_id = f'{source_name}-revised-{uuid.uuid4().hex[:12]}'
                stored, _ = await store_artifact(file_id, path.name, data, tenant)
                source = VaultFileRow(id=file_id, tenant_id=tenant, workspace_id=workspace, owner_id=user,
                    filename=path.name, document_type='txt', storage_backend='local', storage_path=stored,
                    size_bytes=len(data), content_hash=hashlib.sha256(data).hexdigest(), status='ready', security_status='clean')
                if previous is not None:
                    source.version = previous.version + 1
                    source.parent_file_id = previous.id
                db.add(source)
                await db.flush()
                await create_or_replace_structure(db, file_row=source)
                if previous is not None:
                    from cyrenza.cre.deal_documents import invalidate_replaced_vault_evidence
                    previous.is_latest = False
                    if collection_id:
                        from cyrenza.collections import carry_collection_replacement

                        await carry_collection_replacement(session=db, previous_file_id=previous.id,
                            replacement_file_id=source.id)
                    report['invalidation'] = await invalidate_replaced_vault_evidence(db,
                        previous_file_id=previous.id,replacement_file_id=source.id,replacement_hash=source.content_hash)
                file_ids.append(file_id)
                report['sources'].append({'file_id': file_id, 'path': str(storage / stored),
                    'fixture_origin': 'generated:september-2026-operating' if case == 'operating' else str(path),
                    'sha256': source.content_hash})
            if collection_id and not resumed:
                from cyrenza.collections import add_collection_files, require_collection

                actor = AuthContext(tenant_id=tenant, user_id=user)
                collection = await require_collection(collection_id, auth=actor, session=db, workspace_id=workspace)
                await add_collection_files(collection=collection, file_ids=file_ids, auth=actor, session=db)
            await db.commit()
        instruction = (
            'Compare the two attached Northbank lender proposals. We need USD 1 million and will hold '
            'the financing for its full 24-month term. Establish the nominal borrowing cost over that '
            'period, including all stated interest and fees but excluding repayment of principal. '
            'Use a sourced comparison table and produce a short recommendation document for my review. '
            'Recommend the lower-cost proposal if the other stated terms are comparable; identify '
            'any material unresolved issue. Do not approve or accept financing on my behalf.'
        )
        if collection_id:
            instruction = instruction.replace("two attached Northbank lender proposals", "two Northbank lender proposals in this Collection")
        if variant == "short_term":
            instruction = instruction.replace("24-month", "12-month")
        report['instruction'] = instruction
        if case == 'question':
            instruction = 'What does debt yield tell a lender, and why is it not the same as DSCR? Keep it concise.'
            report['instruction'] = instruction
        elif case == 'operating':
            instruction = (
                'Reconcile September 2026 property actual expenses against budget in USD. '
                'Use a sourced comparison and produce a concise owner update in DOCX. '
                'Show actual minus budget for the expense lines; identify the movements, '
                'but do not infer causes that are not established by the supplied evidence.'
            )
            report['instruction'] = instruction
        if resumed:
            instruction = 'Alpha has revised its origination fee to USD 2,500. The attached revised Alpha proposal replaces its earlier proposal; all other terms are unchanged. Update the comparison and recommendation, keeping the earlier output intact.'
            if collection_id:
                instruction = instruction.replace("attached revised Alpha proposal", "revised Alpha proposal in this Collection")
            if case == 'operating':
                instruction = (
                    'The corrected September statement replaces the earlier actuals statement. '
                    'The management fee is now USD 7,500; all other lines and the budget are unchanged. '
                    'Update the same expense comparison and owner DOCX, preserving the earlier output. '
                    'Do not invent a reason for the correction or for the expense movements.'
                )
            report['instruction'] = instruction
        original_store = None
        if case == 'document_failure':
            from cyrenza.exceptions import StorageError
            from cyrenza.vault import storage as storage_module

            original_store = storage_module.store_artifact

            async def unavailable_output(*args, **kwargs):
                report['injected_document_storage_failures'] = report.get('injected_document_storage_failures', 0) + 1
                raise StorageError('Controlled document storage outage')

            storage_module.store_artifact = unavailable_output
            report['fault_injection'] = 'Document output storage unavailable after source setup; live model and other services unchanged.'
        try:
            async with asyncio.timeout(args.timeout_seconds):
                async with factory() as db:
                    async for frame in project_public_stream(run_pipeline(request=ChatRequest(message=instruction, workspace_id=workspace,
                        conversation_id=conversation, collection_id=collection_id, vault_file_ids=[] if collection_id else file_ids,
                        tabular_context={'tabular_id':resumed['tables'][0]['id']} if resumed and not args.new_conversation else None),
                        auth=AuthContext(tenant_id=tenant, user_id=user), registry=registry, db=db, redis=redis)):
                        report['events'].append(frame.decode())
                    await db.commit()
                while TASK_MANAGER.active_count():
                    await asyncio.sleep(0.25)
        except Exception as exc:
            report['execution_error'] = {'type': type(exc).__name__, 'message': str(exc)[:300]}
        finally:
            await shutdown_task_manager()
            if original_store is not None:
                storage_module.store_artifact = original_store
        async with factory() as db:
            messages = (await db.scalars(select(MessageRow).where(MessageRow.conversation_id == conversation).order_by(MessageRow.sequence))).all()
            report['messages'] = [{'role': message.role, 'content': message.content, 'tool_calls': message.tool_calls,
                                   'context_receipt': (message.metadata_ or {}).get('context_receipt')} for message in messages]
            tables = (await db.scalars(select(TabularTableRow).where(TabularTableRow.tenant_id == tenant))).all()
            report['tables'] = []
            for table in tables:
                columns = (await db.scalars(select(TabularColumnRow).where(TabularColumnRow.tabular_id == table.id))).all()
                rows = (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table.id))).all()
                cells = (await db.scalars(select(TabularCellRow).where(TabularCellRow.tabular_id == table.id))).all()
                report['tables'].append({'id': table.id, 'title': table.title, 'status': table.status,
                    'deal_id': table.deal_id,
                    'columns': [{'id': col.id, 'label': col.label, 'mode': col.mode} for col in columns],
                    'rows': [{'id': row.id, 'label': row.label} for row in rows],
                    'cells': [{'row_id': cell.row_id, 'column_id': cell.column_id, 'value': cell.value,
                               'status': cell.execution_status, 'is_stale': cell.is_stale,
                               'error': cell.error, 'sources': cell.provenance_sources} for cell in cells]})
            report['deal_context_ids'] = list((await db.scalars(select(DealRow.id).where(DealRow.tenant_id == tenant))).all())
            runs = (await db.scalars(select(TabularRunRow).where(TabularRunRow.tenant_id == tenant))).all()
            report['runs'] = [{'id': run.id, 'status': run.status, 'error': run.error} for run in runs]
            artifacts = (await db.scalars(select(ArtifactRow).where(ArtifactRow.tenant_id == tenant))).all()
            report['documents'] = [{'id': row.id, 'title': row.title, 'path': str(storage / row.storage_path),
                                    'format': row.format, 'metadata': row.metadata_} for row in artifacts]
        # These expected results are never supplied to the Assistant.
        report['independent_expected'] = {'alpha_total_usd': 140000, 'beta_total_usd': 135000,
                                          'preferred': 'Beta Bank', 'saving_usd': 5000}
        if variant == "short_term":
            report['independent_expected'] = {'alpha_total_usd': 80000, 'beta_total_usd': 70000,
                'preferred': 'Beta Bank', 'saving_usd': 10000}
        if case == 'missing_fee':
            report['independent_expected'] = {'alpha_total_usd':80000 if variant == 'short_term' else 140000, 'beta_total_usd':None,
                'preferred':None, 'missing_input':"Beta Bank's unconfirmed origination fee"}
        elif case == 'question':
            report['independent_expected'] = {'debt_yield':'annual NOI / loan principal',
                'dscr':'period-matched NOI / debt service', 'market_threshold_not_requested':True}
        elif case == 'operating':
            report['independent_expected'] = operating_expected(revised=bool(resumed))
        if resumed:
            if case != 'operating':
                report['independent_expected'] = {'alpha_total_usd':122500,'beta_total_usd':135000,'preferred':'Alpha Bank','saving_usd':12500}
            if case != 'operating' and variant == "short_term":
                report['independent_expected'] = {'alpha_total_usd': 62500, 'beta_total_usd': 70000,
                    'preferred': 'Alpha Bank', 'saving_usd': 7500}
            report['previous_observation'] = str(args.resume_observation)
            report['previous_conversation_id'] = resumed['conversation_id']
            report['previous_document_ids'] = [doc['id'] for doc in resumed['documents']]
            current_docs = {doc['id']:doc for doc in report['documents']}
            report['revision_checks'] = {
                'same_table_identity': [table['id'] for table in report['tables']] == [table['id'] for table in resumed['tables']],
                'same_subject_identities': {row['id'] for table in report['tables'] for row in table['rows']} ==
                                          {row['id'] for table in resumed['tables'] for row in table['rows']},
                'previous_output_bytes_unchanged': all(identifier in current_docs and
                    hashlib.sha256(Path(current_docs[identifier]['path']).read_bytes()).hexdigest() == digest
                    for identifier,digest in previous_hashes.items()),
                'previous_outputs_marked_stale': all((current_docs.get(identifier, {}).get('metadata') or {}).get('is_stale') is True
                                                    for identifier in previous_hashes),
            }
        report['mechanical_checks'] = mechanical_checks(report) if case in {'complete', 'operating'} else {
            'no_document_saved': not report['documents'],
            'storage_fault_exercised': bool(report.get('injected_document_storage_failures')) if case == 'document_failure' else None,
        }
        report['communication_adjudicated'] = False
        report['elapsed_seconds'] = round(time.monotonic() - started, 2)
        report['boundary'] = 'Live model; generated text documents; source storage/structure seeded, not upload/OCR acceptance; no firm publication, approval or independent professional adjudication.'
        return report
    finally:
        await providers.close_llm_providers()
        await admin.dispose()
        await close_redis()
        await close_db()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--output-directory', type=Path,
        help='Retain this fictional diagnostic and its source/output bytes in a unique child of this directory')
    parser.add_argument('--resume-observation', type=Path, help='Run the source-correction follow-up against this prior controlled observation')
    parser.add_argument('--collection', action='store_true', help='Use durable Collection material with no current-turn file IDs')
    parser.add_argument('--variant', choices=('standard', 'short_term'), default='standard',
        help='Use the 24-month or 12-month fictional package; a revision retains its original variant')
    parser.add_argument('--new-conversation', action='store_true', help='Revise prior Collection work from a fresh conversation without supplying its table ID')
    parser.add_argument('--case', choices=('complete', 'missing_fee', 'document_failure', 'question', 'operating'), default='complete',
        help='Bounded live Assistant communication cases; not a general evaluation framework')
    parser.add_argument('--allow-model', action='store_true', help='Explicitly permit bounded configured-provider calls with fictional evidence')
    parser.add_argument('--max-provider-calls', type=int, default=32)
    parser.add_argument('--timeout-seconds', type=int, default=300)
    args = parser.parse_args()
    if args.resume_observation and args.case not in {'complete', 'operating'}:
        parser.error('Only complete financing and operating assignments support source-revision continuation')
    if args.case == 'operating' and args.variant != 'standard':
        parser.error('The operating package has one fixed September 2026 accounting period')
    if args.new_conversation and not args.resume_observation:
        parser.error('--new-conversation requires --resume-observation from a Collection case')
    if not args.allow_model or not 1 <= args.max_provider_calls <= 40 or not 30 <= args.timeout_seconds <= 600:
        parser.error('Explicit --allow-model, 1–40 provider calls and 30–600 seconds are required')
    storage = configure(args.database, args.output_directory)
    if args.resume_observation:
        # Keep source bytes available in the same isolated storage root.
        original = args.resume_observation.resolve().parent
        if not original.name.startswith('cyrenza-lender-evaluation-'):
            parser.error('Resume the original isolated observation path, not a copied report')
        os.environ['LOCAL_STORAGE_PATH'] = str(original)
        storage = original
    report = asyncio.run(evaluate(args, storage))
    output = storage / ('revision-observation.json' if args.resume_observation else 'observation.json')
    output.write_text(json.dumps(report, indent=2, default=str) + '\n')
    print(json.dumps({'observation': str(output), 'elapsed_seconds': report['elapsed_seconds'],
                      'provider_calls': len(report['provider_calls']), 'tables': len(report['tables']),
                      'documents': len(report['documents']), 'execution_error': report.get('execution_error'),
                      'mechanical_checks':report['mechanical_checks'], 'production_ready': False}))


def operating_source_bytes(*, revised: bool = False) -> dict[str, bytes]:
    """One fixed fictional September package, never expected tool responses."""
    actual = ("CONTROLLED FICTIONAL OPERATING STATEMENT - SEPTEMBER 2026 - USD\n"
        "Repairs and maintenance: USD 18,500.\nManagement fee: USD 9,000.\nUtilities: USD 8,000.\n"
        "These are expense amounts for September only. No explanation of the variances is provided.\n")
    if revised:
        actual = actual.replace("USD 9,000.", "USD 7,500.")
    return {"actuals": actual.encode(), "budget": (
        b"CONTROLLED FICTIONAL PROPERTY BUDGET - SEPTEMBER 2026 - USD\n"
        b"Repairs and maintenance: USD 12,000.\nManagement fee: USD 7,500.\nUtilities: USD 8,200.\n"
        b"These are budgeted expenses for September only.\n")}


def operating_expected(*, revised: bool = False) -> dict:
    return {"period": "September 2026", "currency": "USD", "variance_basis": "actual_minus_budget",
        "variances_usd": {"Repairs and maintenance": 6500, "Management fee": 0 if revised else 1500,
            "Utilities": -200}, "cause_established": False}


def operating_mechanical_checks(report: dict) -> dict:
    """Check persisted signed calculations and current documents, not judgment."""
    import re
    from decimal import Decimal, InvalidOperation

    def key(value):
        return re.sub(r"[^a-z0-9]", "", value.casefold().replace("&", "and"))

    tables = report.get("tables") or []
    expected = {key(label): Decimal(str(value)) for label, value in
        (report.get("independent_expected") or {}).get("variances_usd", {}).items()}
    recorded: dict[str, list] = {}
    for table in tables:
        columns = {column["id"] for column in table["columns"] if column["mode"] == "deterministic_calculation"
            and "variance" in column["label"].casefold()}
        rows = {row["id"]: key(row["label"]) for row in table["rows"]}
        for cell in table["cells"]:
            if cell["column_id"] not in columns or cell["status"] != "completed":
                continue
            value = cell.get("value")
            try:
                number = Decimal(str(value)) if value is not None and not isinstance(value, bool) else Decimal("NaN")
            except InvalidOperation:
                number = Decimal("NaN")
            recorded.setdefault(rows[cell["row_id"]], []).append(number)
    identifiers = {table["id"] for table in tables}
    documents = [document for document in report.get("documents") or []
        if document.get("id") not in report.get("previous_document_ids", [])]
    return {
        "one_table_three_subjects": len(tables) == 1 and len(tables[0]["rows"]) == 3,
        "all_cells_completed": bool(tables) and all(table["cells"] and all(
            cell["status"] == "completed" for cell in table["cells"]) for table in tables),
        "correct_signed_service_variances": bool(expected) and all(recorded.get(label) == [value]
            for label, value in expected.items()),
        "document_preserves_table_claims": bool(documents) and all(document.get("format") == "docx"
            and not (document.get("metadata") or {}).get("is_stale")
            and any(claim.get("tabular_id") in identifiers for claim in
                (document.get("metadata") or {}).get("tabular_document", {}).get("claims", []))
            for document in documents),
        "no_fabricated_deal": report.get("deal_context_ids") == []
            and all(table.get("deal_id") is None for table in tables),
        "assistant_turn_finished_without_error": public_turn_completed(report),
        "professional_commentary_adjudicated": False,
    }


def public_turn_completed(report: dict) -> bool:
    """Saved files alone do not prove a completed Assistant interaction."""
    from cyrenza.pipeline.public_stream import _parse_frame

    events = [parsed for frame in report.get("events") or []
        if (parsed := _parse_frame(frame.encode())) is not None]
    stops = [data for kind, _, data in events if kind == "message_stop"]
    return bool(stops and stops[-1].get("stop_reason") == "end_turn"
        and not any(kind == "stream_error" for kind, _, _ in events)
        and not report.get("execution_error") and not report.get("provider_call_budget_exhausted"))


def mechanical_checks(report: dict) -> dict:
    """Check persisted arithmetic, not whether a model says it completed work.

    This never grades professional judgment or promotes corpus readiness.
    """
    import re
    from decimal import Decimal

    if report.get('case') == 'operating':
        return operating_mechanical_checks(report)
    tables = report.get('tables') or []
    expected = {lender:Decimal(report.get('independent_expected', {}).get(f'{lender}_total_usd', default))
                for lender,default in [('alpha',140000),('beta',135000)]}
    totals = {}
    for table in tables:
        cost_columns = {col['id'] for col in table['columns'] if col['mode'] == 'deterministic_calculation'
                        and re.search(r'total.*(?:borrowing|cost)', col['label'], re.I)}
        rows = {row['id']: row['label'].casefold() for row in table['rows']}
        for cell in table['cells']:
            if cell['column_id'] not in cost_columns or cell['status'] != 'completed':
                continue
            for lender in expected:
                if lender in rows[cell['row_id']]:
                    totals.setdefault(lender, []).append(Decimal(str(cell['value'])))
    table_ids = {table['id'] for table in tables}
    documents = [doc for doc in report.get('documents') or [] if doc.get('id') not in report.get('previous_document_ids', [])]
    return {
        'one_table_two_subjects': len(tables) == 1 and len(tables[0]['rows']) == 2,
        'all_cells_completed': bool(tables) and all(table['cells'] and all(cell['status'] == 'completed' for cell in table['cells']) for table in tables),
        'correct_service_calculated_costs': all(totals.get(key) == [value] for key, value in expected.items()),
        'document_preserves_table_claims': bool(documents) and all(
            any(claim.get('tabular_id') in table_ids for claim in (doc.get('metadata') or {}).get('tabular_document', {}).get('claims', []))
            and not (doc.get('metadata') or {}).get('is_stale') for doc in documents),
        'criterion_recommendation_recorded': bool(documents) and all(
            (doc.get('metadata') or {}).get('tabular_document', {}).get('kind') == 'recommendation'
            and (doc.get('metadata') or {}).get('tabular_document', {}).get('ranking')
            for doc in documents),
        'assistant_turn_finished_without_error': public_turn_completed(report),
        'professional_recommendation_adjudicated': False,
    }


if __name__ == '__main__':
    main()
