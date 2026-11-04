from __future__ import annotations

from wpsrt.tags import CLASSES, LABELS, LOOKUP_TABLE, TAG_LABELS, UNIQUE_TAG_SET


def test_every_label_maps_to_a_known_class():
    assert set(LOOKUP_TABLE) == set(LABELS)
    assert set(LOOKUP_TABLE.values()) <= set(CLASSES)


def test_every_class_has_labels():
    assert set(LOOKUP_TABLE.values()) == set(CLASSES)


def test_labels_are_unique():
    assert len(LABELS) == len(set(LABELS))


def test_tag_labels_are_unique():
    assert len(TAG_LABELS) == len(set(TAG_LABELS))


def test_unique_tag_set_unions_tag_and_class_labels():
    assert UNIQUE_TAG_SET == set(TAG_LABELS) | set(LABELS)


def test_nsfw_vocabulary_includes_extended_labels():
    for label in ("lewd", "piercing", "pr0n"):
        assert label in LOOKUP_TABLE
        assert LOOKUP_TABLE[label] == "NSFW"
