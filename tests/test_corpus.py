import pytest

from app.parser import condition
from scripts.corpus import CASES


@pytest.mark.parametrize(("words", "expected"), CASES)
def test_spoken_phrase_links_to_keyword(words, expected):
    fact, op, value = expected
    text = "If " + words + ", then hold it for the analysts as mule activity and keep checking the rest."
    assert condition(text) == dict(fact=fact, op=op, value=value)


from scripts.corpus import ROUND1, ROUND2, ROUND3


@pytest.mark.parametrize(("text", "expected"), ROUND1 + ROUND2 + ROUND3)
def test_full_rule_regressions(text, expected):
    assert condition(text) == expected
