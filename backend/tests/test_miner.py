from app.feedback.classifier import ClassifiedEdit
from app.feedback.differ import SectionDiff
from app.feedback.miner import mine_patterns


def test_mines_structural_rule_when_after_uses_bullets():
    diff = SectionDiff(
        section="Risks",
        before="The schedule risk is moderate. The legal risk is low. The financial risk is moderate.",
        after="- Schedule risk: moderate.\n- Legal risk: low.\n- Financial risk: moderate.",
        edit_distance=0.4,
        changed=True,
    )
    classified = [("Risks", ClassifiedEdit(edit_type="structural", rationale="prefers bullets", candidate_rule=""))]
    rules, fs = mine_patterns(draft_type="memo", doc_type=None, classified=classified, diffs=[diff])
    assert any(r.rule_type == "structural" for r in rules)
    assert fs and fs[0]["section"] == "Risks"


def test_terminology_rule_captures_substitution():
    diff = SectionDiff(
        section="Parties",
        before="The other party agreed to the terms.",
        after="The Counterparty agreed to the terms.",
        edit_distance=0.2,
        changed=True,
    )
    classified = [("Parties", ClassifiedEdit(edit_type="terminology", rationale="rename", candidate_rule="Use 'Counterparty' instead of 'other party'."))]
    rules, _ = mine_patterns(draft_type="memo", doc_type=None, classified=classified, diffs=[diff])
    assert any(r.rule_type == "terminology" for r in rules)
