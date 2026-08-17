from app.feedback.differ import compute_section_diffs


def test_section_diff_detects_changes():
    before = "# Memo\n## Parties\nAlice and Bob.\n## Risks\nLow.\n"
    after = "# Memo\n## Parties\nAlice, Bob, and Carol.\n## Risks\nLow.\n"
    diffs = compute_section_diffs(before, after)
    changed = [d for d in diffs if d.changed]
    assert len(changed) == 1
    assert changed[0].section == "Parties"
    assert 0.0 < changed[0].edit_distance < 1.0


def test_section_diff_handles_added_section():
    before = "# Memo\n## Parties\nAlice and Bob.\n"
    after = "# Memo\n## Parties\nAlice and Bob.\n## Risks\nHigh.\n"
    diffs = compute_section_diffs(before, after)
    sections = {d.section for d in diffs}
    assert "Risks" in sections
