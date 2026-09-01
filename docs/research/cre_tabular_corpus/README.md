# CRE Tabular corpus

This corpus deepens one professional outcome before Cyrenza expands breadth:
current-effective lease terms reconciled to a supplied rent roll.

It has three evidence levels that must never be conflated:

1. **Authentic public sources** are immutable documents obtained from an
   authoritative public repository. They prove document handling against real
   source material, but do not by themselves provide a complete assignment or
   professional ground truth.
2. **Controlled reconciliation packages** combine authentic public documents
   with explicitly constructed inputs and known discrepancies. They prove
   end-to-end software behavior. Every constructed byte is declared, and these
   packages never count as production evidence.
3. **Production evidence** consists of complete permissioned, held-out packages
   independently adjudicated by qualified CRE reviewers and executed through
   the durable production path. No client document or sensitive locator is
   committed to this repository.

`catalog.json` inventories levels one and two and contains no claim of
production readiness. `production_evidence_intake.schema.json` defines the
metadata boundary for level three. Actual readiness remains governed by
`cyrenza.quality.tabular_readiness` and source-bound run receipts.

Download and byte-lock the public source inventory with:

```bash
uv run python scripts/prepare_tabular_public_corpus.py
```

Downloaded source bytes and their local lock are written beneath ignored
`data/`. The catalog retains authoritative URLs; the lock proves the exact
bytes used by a local execution.
