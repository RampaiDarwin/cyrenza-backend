"""The BAR — automated quality gates that every Cyrenza agent must clear.

Per the plan at ``/Users/tumelorampai/.claude/plans/linked-doodling-garden.md``,
"all 160 agents perfect" is achievable only if quality is a SYSTEM —
seven CI-enforced gates that every agent passes before shipping.

Gates (status as of plan kickoff):

  1. Smoke (this file, ``test_smoke_per_agent.py``) — agent loads,
     registers, tools resolve, system prompt assembles.
  2. Golden-prompt (``test_golden_per_agent.py``) — 3-5 canonical
     prompts → artifact, reviewer passes, citations valid.
  3. Discipline (``test_discipline_per_agent.py``) — no duplicate
     Flags, tool-failure narration, continuity openers, emojis.
  4. Produces (``tests/test_agent_produces_resolves.py``) — already
     mature; lives outside ``tests/bar/`` for historical reasons.
  5. Routing (``test_routing_per_agent.py``) — representative
     corpus routes to the agent; off-topic prompts don't.
  6. Benchmark (``test_benchmark_per_agent.py``) — blind LLM-judge
     ≥60% win-rate vs named comp.
  7. Voice (``voice_probe/test_voice_per_agent.py``) — 15-20-prompt
     style probe scores above threshold.

The gates start lenient and tighten over time as we learn what
"excellence" looks like. The point is the BAR exists; the height
of the bar can rise.
"""
