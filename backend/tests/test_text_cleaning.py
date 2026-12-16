"""Names and titles other people see are cleaned of invisible and direction-changing characters.

A right-to-left override (U+202E) makes "Alice\u202egpj.exe" display as "Aliceexe.jpg"; zero-width
characters let two accounts look identical. Both are removed from user names and project titles
before they are stored.
"""

from app.schemas import clean_line

SPOOF = "Ali‮ce​⁦x⁩\x07﻿"


def test_clean_line_drops_bidi_zero_width_and_control_characters():
    assert clean_line(SPOOF) == "Alicex"
    assert clean_line("  Priya   Rao ") == "Priya Rao"
    assert clean_line("Zoë 李") == "Zoë 李"


def test_register_stores_a_clean_name(client):
    res = client.post(
        "/api/auth/register", json={"email": "s@x.edu", "name": SPOOF, "password": "password123"}
    )
    assert res.status_code == 201
    assert res.json()["user"]["name"] == "Alicex"


def test_a_name_of_only_invisible_characters_is_refused(client):
    res = client.post("/api/auth/register", json={"email": "t@x.edu", "name": "​‮", "password": "password123"})
    assert res.status_code == 422


def test_project_titles_are_cleaned(client, student, project):
    body = {"title": "Crop‮ Disease", "idea": "x", "start_date": "2026-01-01", "deadline": "2026-05-01"}
    created = client.post("/api/projects", json=body, headers=student.headers)
    assert created.status_code == 201 and created.json()["title"] == "Crop Disease"
    patched = client.patch(f"/api/projects/{project.id}", json={"title": "A​B"}, headers=student.headers)
    assert patched.status_code == 200 and patched.json()["title"] == "AB"


def test_emoji_sequences_keep_their_joiner():
    """U+200D joins emoji into one (a family, a flag): it changes no text direction, so it stays."""
    from app.schemas import clean_line

    family = "\U0001f468‍\U0001f469‍\U0001f467"
    assert clean_line(f"Team {family}") == f"Team {family}"
    assert clean_line("a​b‮c") == "abc"
