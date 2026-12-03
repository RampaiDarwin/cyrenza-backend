# Backend Subsystem Disposition

**Status:** historical Phase 0 inventory, reconciled in part on 6 September 2026.
The product constitution controls current implementation; the existing
canonical convergence register and remediation ledger record verified closure.

This register prevents accidental preservation of historical platform
complexity. `Investigate` means no destructive change is allowed until call
sites, data ownership, and product value are proven.

| Surface | Decision | Reason and destination |
|---|---|---|
| FastAPI application | Keep | One modular application and public API |
| PostgreSQL models and Alembic | Keep, simplify | Authoritative CRE state; split migration and runtime privileges |
| PostgreSQL RLS | Keep, strengthen | Defense in depth; verify exact policies and remove runtime bypass power |
| Redis | Keep, narrow | sessions, rate limits, SSE and durable coordination only |
| Object storage | Keep, strengthen | Vault originals and outputs; add quarantine and lifecycle controls |
| `cyrenza/cre` | Keep, deepen | Deterministic CRE transaction engine |
| `routers/cre_*` | Keep, consolidate | Deals application boundary |
| Vault | Keep, redesign ingestion | Source-of-record documents and evidence |
| Artifacts and citations | Keep, simplify | One typed evidence and output contract |
| Firm Intelligence | Keep, consolidate | Curated firm decisions, criteria, precedents and outcomes |
| Conversations and chat | Keep, simplify | New instruction and the same Assistant interaction history |
| Agent definitions | Simplify | one assistant plus internal CRE skills |
| Pipeline | Simplify | orchestration, streaming and tool execution only |
| Tool registry | Simplify | typed CRE skills; remove generic or duplicate tools |
| Memory | Keep, narrow | conversation continuity and explicit user corrections only; autonomous consolidation and user profiling removed |
| Generic knowledge package | Governed publication only | artifact auto-ingestion was removed; completed work cannot silently become firm knowledge |
| RAG | Keep, simplify and benchmark | permission-first retrieval; retain enhancements only if measured |
| Weaviate | Keep native tenant model | V2 document and memory collections use native physical tenant isolation; legacy shared collections are rollback-only |
| Batch and corpus analysis | Keep internal, narrow | multi-document Deal and Vault review only; no independent product or corpus-budget administration |
| Entity graph | Investigate | must prove CRE retrieval benefit against a benchmark |
| HyDE and reranking | Investigate | disabled unless benchmarked improvement justifies cost and risk |
| Agent consultations | No runtime workforce | one Assistant definition remains; legacy markers are not authorization to restore specialist agents |
| Routing decisions | Removed control plane | expert routing and the separate intent classifier are removed; do not recreate them |
| Generic templates | Consolidate | CRE work-product templates under outputs |
| Billing | Investigate | retain only if tied to commercial packaging and metering |
| Generic admin routers | Replace | tenant administration and platform operations must be separate |
| Local authentication | Replace in production | Auth0 identity; internal authorization remains authoritative |
| API keys | Replace authorization | typed scopes, expiry, service identities and route enforcement |
| Connector encryption | Keep, strengthen | KMS-rooted key management and audited rotation |
| Scheduler | Keep, narrow | durable production recovery, connector sync, retention and bounded maintenance; no artifact-to-firm auto-ingestion or autonomous memory jobs |
| `learning`, `rollout`, `workflows` | Remove residue | no active source ownership; remove compiled and historical residue |
| GCP Terraform | Investigate then replace/align | currently incomplete and contradicts the AWS charter |
| AWS infrastructure charter | Revalidate | target decision must be founder-approved against customer geography and cost |
| Compliance packs | Quarantine from claims | target controls are not assurance evidence |

## Decision Test

A subsystem remains only if all answers are explicit:

1. Which Assistant instruction/result, evidence, firm knowledge, platform lifecycle or security responsibility does it serve?
2. What authoritative data does it own?
3. Why is a simpler implementation insufficient?
4. How is tenant access enforced?
5. How is quality or reliability measured?
6. What production failure does it handle?
7. Which tests prove its user-facing behavior?

Failure to answer is a removal or consolidation signal.
