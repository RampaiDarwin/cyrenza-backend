"""Static release-image security invariants."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_docker_context_excludes_secrets_and_repository_state():
    patterns = {
        line.strip()
        for line in (ROOT / ".dockerignore").read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }

    assert ".git" in patterns
    assert ".env" in patterns
    assert ".env.*" in patterns
    assert ".venv" in patterns
    assert "data" in patterns
    assert "tests" in patterns


def test_runtime_image_is_minimal_and_unprivileged():
    dockerfile = (ROOT / "Dockerfile").read_text()

    assert " AS builder" in dockerfile
    assert " AS runtime" in dockerfile
    assert "COPY . ." not in dockerfile
    assert "COPY --from=builder /opt/venv /opt/venv" in dockerfile
    assert "USER 10001:10001" in dockerfile

    runtime = dockerfile.split(" AS runtime", 1)[1]
    assert "build-essential" not in runtime
