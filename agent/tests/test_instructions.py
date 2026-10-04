from __future__ import annotations

from agent.agent import _render_instructions

PUBLIC_CONTEXT = {
    "room_title": "The Blackwood Manor Affair",
    "synopsis": "Lord Blackwood has vanished.",
    "puzzles": [
        {"id": "scorched_letter", "description": "A partly burned letter covered in numbers."},
        {"id": "askew_portrait", "description": "A crooked portrait beside the fireplace."},
    ],
    "team_name": "The Testers",
    "group_size": 4,
    "occasion": "birthday",
    "player_names": ["Ada", "Grace"],
}


def test_instructions_include_persona_and_session_facts():
    rendered = _render_instructions("PERSONA RULES GO HERE", PUBLIC_CONTEXT)
    assert "PERSONA RULES GO HERE" in rendered
    assert "The Blackwood Manor Affair" in rendered
    assert "The Testers" in rendered
    assert "birthday" in rendered
    assert "Ada" in rendered and "Grace" in rendered
    assert "scorched_letter" in rendered
    assert "A partly burned letter covered in numbers." in rendered


def test_instructions_handle_missing_occasion_and_names_gracefully():
    context = {**PUBLIC_CONTEXT, "occasion": "", "player_names": []}
    rendered = _render_instructions("PERSONA", context)
    assert "no particular occasion" in rendered
    assert "unnamed so far" in rendered
