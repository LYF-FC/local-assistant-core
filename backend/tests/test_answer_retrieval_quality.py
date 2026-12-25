"""Spec 123 gate: household questions reach the right document and the right lines (pure functions)."""

import json

import pytest
from answer_quality_corpus import HELD_OUT, LIBRARY, QUESTIONS

from app import document_retrieval as retrieval

DOCUMENTS = [(name, text, title) for name, (title, text) in LIBRARY.items()]
METADATA = 1100  # about what one source adds besides its text


def offered(question, budget=16384):
    ranking = retrieval.rank(DOCUMENTS, question)

    def body(part):
        name, start, end = part
        return "\n".join(LIBRARY[name][1].split("\n")[start - 1 : end])

    def fits(parts, share):
        size = sum(METADATA + len(json.dumps(body(p), ensure_ascii=False).encode()) for p in parts)
        return size <= budget * share

    return ranking, [(part[0], body(part)) for part in retrieval.select(ranking.matches, fits)]


@pytest.mark.parametrize("question,document,needle", QUESTIONS, ids=[q[0] for q in QUESTIONS])
def test_question_reaches_its_document_and_its_lines(question, document, needle):
    ranking, parts = offered(question)
    if document is None:
        assert parts == [] and ranking.unmatched
        return
    assert parts and parts[0][0] == document, [(m.document, m.score) for m in ranking.matches[:4]]
    assert any(name == document and needle in text for name, text in parts)


@pytest.mark.parametrize("budget", [4096, 8192])
def test_smaller_budgets_still_hold_the_answer_of_a_long_contract(budget):
    _, parts = offered("Quel est le préavis pour quitter mon appartement ?", budget)
    assert any(name == "bail" and "trois mois" in text for name, text in parts)


def test_an_absent_supplier_is_reported_and_not_silently_replaced():
    ranking, _ = offered("Quel est le montant de la facture Engie ?")
    assert ranking.unmatched == [7]  # the eighth word, "Engie"


def test_two_equal_documents_make_the_question_ambiguous():
    bills = [
        ("a", "EDF\nFacture\nTotal TTC 10,00", "EDF septembre"),
        ("b", "EDF\nFacture\nTotal TTC 20,00", "EDF octobre"),
    ]
    assert retrieval.rank(bills, "Total de la facture EDF ?").ambiguous
    named = retrieval.rank(bills, "Total de la facture EDF octobre ?")
    assert not named.ambiguous and named.matches[0].document == "b"


def test_held_out_questions_reach_their_lines_at_least_seven_times_in_eight():
    reached = [
        any(name == document and needle in text for name, text in offered(question)[1])
        for question, document, needle in HELD_OUT
    ]
    assert sum(reached) >= len(HELD_OUT) * 7 / 8, reached
