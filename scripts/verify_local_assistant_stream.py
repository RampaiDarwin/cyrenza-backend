#!/usr/bin/env python3
"""Exercise one complete local Assistant stream against the running service.

This is a local acceptance check, not a synthetic pipeline test.  It proves
that the supported development identity can start a conversation, receive the
canonical SSE protocol, recover the completed stream, and reload the durable
conversation without exposing a private token in command output.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from typing import Any

import httpx


class AcceptanceError(RuntimeError):
    """A required local Assistant invariant did not hold."""


def _require(response: httpx.Response, expected: int, action: str) -> Any:
    if response.status_code != expected:
        raise AcceptanceError(
            f"{action} returned {response.status_code}: {response.text[:500]}"
        )
    return response.json()


def _events(lines: Iterator[str]) -> Iterator[tuple[str, str | None, dict[str, Any]]]:
    event_type: str | None = None
    event_id: str | None = None
    for line in lines:
        if not line:
            continue
        if line.startswith("event: "):
            event_type = line[7:].strip()
        elif line.startswith("id: "):
            event_id = line[4:].strip()
        elif line.startswith("data: ") and event_type:
            try:
                payload = json.loads(line[6:])
            except json.JSONDecodeError as exc:
                raise AcceptanceError("Assistant stream returned invalid JSON") from exc
            yield event_type, event_id, payload
            event_type = None
            event_id = None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument(
        "--prompt",
        default=(
            "In two concise sentences, explain debt yield and why a CRE lender "
            "uses it."
        ),
    )
    args = parser.parse_args()

    client = httpx.Client(
        base_url=args.base_url,
        timeout=httpx.Timeout(300.0, connect=10.0),
    )
    try:
        token = _require(
            client.get("/v1/auth/dev-token"),
            200,
            "obtain local development identity",
        )["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        workspaces = _require(
            client.get("/v1/workspaces", headers=headers),
            200,
            "load local workspaces",
        )
        if not workspaces:
            raise AcceptanceError("Local development identity has no workspace")
        workspace_id = workspaces[0]["workspace_id"]

        event_types: list[str] = []
        event_ids: list[str] = []
        conversation_id: str | None = None
        with client.stream(
            "POST",
            "/v1/chat/completions",
            headers=headers,
            json={
                "message": args.prompt,
                "workspace_id": workspace_id,
                "stream": True,
                "show_thinking": False,
            },
        ) as response:
            if response.status_code != 200:
                response.read()
                raise AcceptanceError(
                    f"start Assistant stream returned {response.status_code}: "
                    f"{response.text[:500]}"
                )
            stream_id = response.headers.get("x-stream-id")
            if not stream_id:
                raise AcceptanceError("Assistant stream omitted X-Stream-ID")
            for event_type, event_id, payload in _events(response.iter_lines()):
                event_types.append(event_type)
                if event_id:
                    event_ids.append(event_id)
                if event_type == "message_start":
                    conversation_id = payload.get("message", {}).get("conversation_id")

        required = {
            "message_start",
            "content_block_start",
            "content_block_delta",
            "content_block_stop",
            "message_delta",
            "message_stop",
        }
        missing = required - set(event_types)
        if missing:
            raise AcceptanceError(f"Assistant stream omitted {sorted(missing)}")
        if not conversation_id:
            raise AcceptanceError("Assistant stream omitted the conversation identifier")

        state = _require(
            client.get(
                f"/v1/chat/completions/{stream_id}/state",
                headers=headers,
            ),
            200,
            "load completed stream state",
        )
        if state["status"] != "completed" or not state["content"].strip():
            raise AcceptanceError("Completed stream state is not durable and readable")

        detail = _require(
            client.get(
                f"/v1/conversations/{conversation_id}",
                headers=headers,
            ),
            200,
            "reload durable conversation",
        )
        roles = [message["role"] for message in detail["messages"]]
        if roles[-2:] != ["user", "assistant"]:
            raise AcceptanceError(
                f"Durable conversation has the wrong terminal roles: {roles}"
            )
        if not detail["title"].strip() or detail["title"] == "New conversation":
            raise AcceptanceError("Conversation was not given a meaningful title")

        replay_event_types: list[str] = []
        with client.stream(
            "GET",
            f"/v1/chat/completions/{stream_id}/resume",
            headers=headers,
        ) as response:
            if response.status_code != 200:
                response.read()
                raise AcceptanceError(
                    f"replay Assistant stream returned {response.status_code}: "
                    f"{response.text[:500]}"
                )
            for event_type, _event_id, _payload in _events(response.iter_lines()):
                replay_event_types.append(event_type)
        if "message_stop" not in replay_event_types:
            raise AcceptanceError("Completed stream replay omitted its terminal event")

        print("LOCAL ASSISTANT STREAM PASSED")
        print(f"  conversation_id: {conversation_id}")
        print(f"  stream_id: {stream_id}")
        print(f"  durable title: {detail['title']}")
        print(f"  live events: {len(event_types)}")
        print(f"  replay events: {len(replay_event_types)}")
        return 0
    except (httpx.HTTPError, AcceptanceError, KeyError, IndexError) as exc:
        print(f"LOCAL ASSISTANT STREAM FAILED: {exc}")
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
