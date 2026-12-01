import pytest

from emporio.policies import TOPICS, get_policy


def test_hours():
    assert "09:00 às 13:00" in get_policy("hours")


def test_returns_has_only_its_section():
    text = get_policy("returns")
    assert "7 (sete) dias corridos" in text and "Frete grátis" not in text


def test_all_topics_resolve():
    for t in TOPICS:
        assert get_policy(t).startswith("## ")


def test_unknown_topic():
    with pytest.raises(KeyError):
        get_policy("nope")
