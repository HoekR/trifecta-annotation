"""Whole-entry hiding in the long-tail test (scripts/long_tail_food.py)."""

from scripts.long_tail_food import entry_labels


CANONICAL = {"ajuin": "ajuin", "uien": "ajuin", "ui": "ajuin", "uyen": "ajuin",
             "boter": "boter", "booter": "boter", "suiker": "suiker"}


def test_hiding_takes_every_label_of_the_entry():
    labels, _ = entry_labels(CANONICAL, {"ajuin"})
    assert labels == {"ajuin", "uien", "ui", "uyen"}


def test_pattern_matches_variants_but_not_other_entries():
    _, rx = entry_labels(CANONICAL, {"ajuin", "boter"})
    assert rx.search("snijd de Uyen fijn")
    assert rx.search("met booter")
    assert not rx.search("doe er suiker bij")


def test_longest_label_wins_and_word_boundaries_hold():
    _, rx = entry_labels(CANONICAL, {"ajuin"})
    assert rx.search("de uien").group(0) == "uien"
    assert not rx.search("quintessens")  # 'ui' inside a word is not a hit
