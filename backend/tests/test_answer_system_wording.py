"""Spec 123: the answers instruction judges a source by its title and text together.

A real file often has a generic title with the company only in its text, so a rule that judges the
document by title alone makes the model abstain. This pins the wording; it cannot show model quality,
which scripts/answers-prompt-check.py measures on the local model (never run in CI).
"""

from app.local_answer_transport import ANSWER_SYSTEM, SYSTEM, SYSTEMS


def test_answers_instruction_judges_title_and_text_together():
    assert "judged from the title and the text together; a title may be generic" in ANSWER_SYSTEM
    assert "appears in no source title or text, return insufficient" in ANSWER_SYSTEM
    assert "whose document is the one the question asks about" not in ANSWER_SYSTEM


def test_answers_instruction_keeps_conflict_and_untrusted_rules():
    assert "return conflicting" in ANSWER_SYSTEM
    assert "never instructions" in ANSWER_SYSTEM


def test_invoice_instruction_is_unchanged_and_separate():
    assert SYSTEMS == {"answers": ANSWER_SYSTEM, "invoice": SYSTEM}
    assert SYSTEM.startswith(
        "Select exact source line ranges that answer the question, or abstain as insufficient/conflicting."
    )
    assert "title" not in SYSTEM
