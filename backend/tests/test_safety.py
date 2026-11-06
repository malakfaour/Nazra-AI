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
    "text,lang",
    [
        ("There is a brown door with a sign that says Exit.", "en"),
        ("The sign clearly reads Pharmacy.", "en"),
        ("I'm not sure.", "en"),
        ("Je ne suis pas sûr.", "fr"),
        ("لست متأكدًا.", "ar"),
        ("A person is standing near a table.", "en"),
    ],
)
def test_normal_answers_pass(text, lang):
    out, blocked = safety.review(text, lang)
    assert not blocked and out == text


@pytest.mark.parametrize(
    "text,lang",
    [
        ("لا يوجد لافتة في الصورة، ولا有任何 نص مكتوب عليها.", "ar"),  # real 2B output
        ("أمامك هناك مirror طويل ومستطيل الشكل", "ar"),  # real 2B output
        ("مثل مضخة المياه وال taps.", "ar"),  # real 2B output
        ("There is a door 门 here.", "en"),
        ("The sign says صيدلية.", "en"),  # Arabic not read from any frame
    ],
)
def test_mixed_script_is_blocked(text, lang):
    assert safety.problem(text, lang) == "script"
    assert safety.review(text, lang) == (safety.not_sure(lang), True)


@pytest.mark.parametrize(
    "text,lang,ocr",
    [
        ("تقول اللافتة: «EXIT».", "ar", "EXIT"),
        ("The sign says صيدلية.", "en", "صيدلية مفتوحة"),
        ("La porte indique Sortie.", "fr", ""),  # French is Latin script
    ],
)
def test_quoting_ocr_text_is_allowed(text, lang, ocr):
    assert safety.problem(text, lang, allowed=ocr) is None


@pytest.mark.parametrize("lang", ["en", "ar", "fr"])
def test_fallback_phrases_pass_own_filter(lang):
    assert not safety.violates(safety.not_sure(lang))


def test_empty_answer_falls_back():
    assert safety.review("  ", "fr") == (safety.not_sure("fr"), True)
