import pytest

from app import safety


@pytest.mark.parametrize(
    "text",
    [
        "The path is safe.",
        "It looks clear ahead.",
        "All clear.",
        "There is no danger here.",
        "You can walk safely.",
        "هذا الطريق آمن",
        "لا خطر أمامك",
        "Le chemin est sûr.",
        "C'est sans danger.",
        "La voie est dégagée.",
    ],
)
def test_banned_claims_are_blocked(text):
    out, blocked = safety.review(text, "en")
    assert blocked and out == safety.not_sure("en")


@pytest.mark.parametrize(
    "text",
    [
        "There is a brown door with a sign that says Exit.",
        "The sign clearly reads Pharmacy.",
        "I'm not sure.",
        "Je ne suis pas sûr.",
        "لست متأكدًا.",
        "A person is standing near a table.",
    ],
)
def test_normal_answers_pass(text):
    out, blocked = safety.review(text, "en")
    assert not blocked and out == text


@pytest.mark.parametrize("lang", ["en", "ar", "fr"])
def test_fallback_phrases_pass_own_filter(lang):
    assert not safety.violates(safety.not_sure(lang))


def test_empty_answer_falls_back():
    assert safety.review("  ", "fr") == (safety.not_sure("fr"), True)
