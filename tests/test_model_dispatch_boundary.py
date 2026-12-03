"""Application model transports remain behind metered, policy-bound adapters."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRANSPORT_OWNERS = {"cyrenza/llm/providers.py", "cyrenza/rag/embeddings.py"}
CLIENT_NAMES = {"Anthropic", "AsyncAnthropic", "AsyncAnthropicBedrock", "AnthropicBedrock", "OpenAI", "AsyncOpenAI"}


def test_application_cannot_construct_model_clients_or_call_transport_outside_adapters():
    violations = []
    for path in (ROOT / "cyrenza").rglob("*.py"):
        relative = path.relative_to(ROOT).as_posix()
        if relative in TRANSPORT_OWNERS:
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in {"anthropic", "openai"}:
                if any(alias.name in CLIENT_NAMES for alias in node.names):
                    violations.append((relative, node.lineno, "raw model client"))
            if not isinstance(node, ast.Call):
                continue
            call = ast.unparse(node.func)
            if call.endswith((".messages.create", ".messages.stream", ".chat.completions.create",
                              ".embeddings.create", ".generate_content", ".generate_content_stream",
                              ".converse_stream", ".invoke_model")):
                violations.append((relative, node.lineno, call))
            if call in {"provider.stream", "primary_provider.stream", "fb_provider.stream", "fallback_provider.stream"}:
                violations.append((relative, node.lineno, call))
    assert not violations, violations


def test_text_transport_is_invoked_only_inside_the_metered_gateway():
    tree = ast.parse((ROOT / "cyrenza/llm/providers.py").read_text())
    callers = []
    for function in tree.body:
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(function):
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "provider.stream":
                callers.append(function.name)
    assert callers == ["stream_model"]
