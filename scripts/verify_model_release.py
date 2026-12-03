"""Verify one operator-approved model release without calling the model."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from cyrenza.security.ai_egress import AIEgressDecision
from cyrenza.security.model_release import verify_model_release


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    for name in ("tenant-id", "model-id", "provider", "endpoint", "purpose", "environment", "commit-sha"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    # This command validates release evidence only. It does not assert that a
    # firm's egress policy, provider contract or database authorization passed.
    decision = AIEgressDecision(
        tenant_id=args.tenant_id, provider=args.provider, endpoint=args.endpoint,
        region="", purpose=args.purpose, data_class="", contract_reference="",
        zero_training=False, max_retention_days=0, authorized=False, reason="release_check_only",
    )
    try:
        result = verify_model_release(
            args.manifest, decision=decision, model_id=args.model_id,
            environment=args.environment, commit_sha=args.commit_sha,
        )
    except (OSError, ValueError, PermissionError) as exc:
        print(json.dumps({"approved": False, "reason": str(exc)}))
        return 2
    print(json.dumps({"approved": True, "model_release": result, "provider_egress_verified": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
