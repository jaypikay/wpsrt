from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from wpsrt.methods import nsfw


class _FakeDetector:
    """Stands in for NudeDetector, returning canned detections per file."""

    def __init__(self, detections: dict[str, list[dict[str, Any]]]) -> None:
        self._detections = detections

    def detect(self, path: str) -> list[dict[str, Any]]:
        return self._detections.get(path, [])


def _patch_detector(
    monkeypatch: pytest.MonkeyPatch, detections: dict[str, list[dict[str, Any]]]
) -> None:
    monkeypatch.setattr(nsfw, "get_detector", lambda: _FakeDetector(detections))


def test_process_file_returns_nsfw_rating_path(
    sample_image: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_detector(
        monkeypatch,
        {
            sample_image.as_posix(): [
                {"class": "FEMALE_BREAST_EXPOSED", "score": 0.9},
                {"class": "BELLY_COVERED", "score": 0.9},
            ]
        },
    )

    target = nsfw.process_file(sample_image)

    assert target.parts[-3:] == ("rating", "NSFW", sample_image.name)


def test_process_file_returns_sfw_rating_path(
    sample_image: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_detector(
        monkeypatch,
        {
            sample_image.as_posix(): [
                {"class": "FEMALE_BREAST_COVERED", "score": 0.2},
                {"class": "FACE_FEMALE", "score": 0.9},
            ]
        },
    )

    target = nsfw.process_file(sample_image)

    assert target.parts[-3:] == ("rating", "SFW", sample_image.name)


def test_process_file_without_detections_is_sfw(
    sample_image: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_detector(monkeypatch, {})

    target = nsfw.process_file(sample_image)

    assert target.parts[-3:] == ("rating", "SFW", sample_image.name)


def test_exceeds_nsfw_threshold_respects_per_class_limits() -> None:
    detections = [
        {"class": "FEMALE_BREAST_EXPOSED", "score": 0.20},
        {"class": "FEMALE_BREAST_EXPOSED", "score": 0.21},
        {"class": "MALE_BREAST_EXPOSED", "score": 0.9},
        {"class": "FACE_FEMALE", "score": 0.99},
    ]

    exceeded = nsfw.exceeds_nsfw_threshold(detections)

    # Strict > comparison: 0.20 exactly at its 0.20 threshold fails,
    # 0.21 passes, and FACE_FEMALE 0.99 exceeds its 0.95 limit.
    assert exceeded == [
        "FEMALE_BREAST_EXPOSED",
        "MALE_BREAST_EXPOSED",
        "FACE_FEMALE",
    ]


def test_exceeds_nsfw_threshold_empty_data() -> None:
    assert nsfw.exceeds_nsfw_threshold([]) == []


def test_has_identifier_above_threshold_matches_class_and_score() -> None:
    detections = [{"class": "FACE_MALE", "score": 0.8}]

    assert nsfw.has_identifier_above_threshold(detections, "FACE_MALE", 0.7) is True
    assert nsfw.has_identifier_above_threshold(detections, "FACE_MALE", 0.8) is False
    assert nsfw.has_identifier_above_threshold(detections, "FACE_FEMALE", 0.1) is False


def test_thresholds_table_covers_expected_classes() -> None:
    assert "FEMALE_GENITALIA_EXPOSED" in nsfw.NSFW_THRESHOLDS
    assert "FEMALE_BREAST_EXPOSED" in nsfw.NSFW_THRESHOLDS
    assert all(0.0 <= value <= 1.0 for value in nsfw.NSFW_THRESHOLDS.values())


def test_create_detector_uses_provider_aware_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: dict[str, Any] = {}

    class _FakeSession:
        def __init__(self, path: str, providers: list[str]) -> None:
            created["model_path"] = path
            created["providers"] = providers

        def get_inputs(self):
            from types import SimpleNamespace

            return [SimpleNamespace(name="input")]

    monkeypatch.setattr(nsfw.onnxruntime, "InferenceSession", _FakeSession)
    monkeypatch.setattr(nsfw, "onnx_providers", lambda: ["CPUExecutionProvider"])
    monkeypatch.setattr(nsfw.os.path, "dirname", lambda _path: "/models")

    detector = nsfw.create_detector()

    assert isinstance(detector, nsfw.ProviderAwareNudeDetector)
    assert created["providers"] == ["CPUExecutionProvider"]
    assert created["model_path"].endswith("320n.onnx")
