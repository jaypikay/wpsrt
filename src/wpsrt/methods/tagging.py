"""Vision-model based tagging of hashed wallpapers.

Reuses the CLIP ``clip-ViT-B-32`` model already used by :mod:`wpsrt.methods.clip`
and a dedicated set of candidate tags to assign ranked tags to images.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import torch
from PIL import Image, UnidentifiedImageError

from wpsrt.methods import clip
from wpsrt.tags import UNIQUE_TAG_SET
from wpsrt.tools.device import get_torch_device

logger = logging.getLogger(__name__)

TAG_LABELS: list[str] = sorted(UNIQUE_TAG_SET)
"""Candidate tags assigned to hashed images by the CLIP vision model."""

PROMPT_TEMPLATES: tuple[str, ...] = (
    "a photo of {label}",
    "an illustration of {label}",
    "a painting of {label}",
    "a digital artwork of {label}",
    "a wallpaper showing {label}",
)
"""Prompt ensemble used to embed each tag, averaging out template-specific bias."""

DEFAULT_TOP_K = 5

CROP_POSITIONS: tuple[float, ...] = (0.0, 0.5, 1.0)
"""Relative offsets of square crops along an image's long axis."""

Z_MIDPOINT = 2.0
"""Standard deviations above the image's mean tag similarity scoring 0.5."""

Z_SHARPNESS = 2.0
"""Steepness of the confidence curve around ``Z_MIDPOINT``."""

MIN_TAG_CONFIDENCE = 0.5
"""Tags scoring below this are never returned."""

EPSILON = 1e-6


def _confidences(cos_scores: Any) -> Any:
    """Scores each tag independently of the others.

    A softmax splits probability among synonyms ("bikini", "swimsuit"), so
    no tag looks confident and an image gets one tag at best. Instead each
    similarity is standardized against the image's own tag distribution and
    squashed with a sigmoid, so several tags can score high together:

        cos 0.29 (mean 0.23, std 0.02) -> z = 3.0 -> confidence 0.88
        cos 0.25 (mean 0.23, std 0.02) -> z = 1.0 -> confidence 0.12

    Args:
        cos_scores: Best cosine similarity per tag, shape ``(len(TAG_LABELS),)``.

    Returns:
        Independent confidences in ``0.0`` to ``1.0``, same shape.
    """
    z_scores = (cos_scores - cos_scores.mean()) / (cos_scores.std() + EPSILON)
    return torch.sigmoid(Z_SHARPNESS * (z_scores - Z_MIDPOINT))


_embeddings: Any = None


def _views(image: Image.Image) -> list[Image.Image]:
    """Splits an image into square views so CLIP sees the whole frame.

    CLIP center-crops to a square, so a 16:9 wallpaper loses its left and
    right thirds. Returns the squashed full frame plus start, middle and
    end squares along the long axis:

        +-----+-----------+-----+
        |  A  |     B     |  C  |   views: full (squashed), A, B, C
        +-----+-----------+-----+

    Args:
        image: RGB image to split.

    Returns:
        A single-item list for square images, otherwise four views.
    """
    width, height = image.size
    side = min(width, height)
    if width == height:
        return [image]

    views = [image.resize((side, side))]
    for fraction in CROP_POSITIONS:
        left = round((width - side) * fraction) if width > height else 0
        top = round((height - side) * fraction) if height > width else 0
        views.append(image.crop((left, top, left + side, top + side)))
    return views


def _get_tag_embeddings() -> Any:
    """Embeds all tags once and caches the result module-wide."""
    global _embeddings
    if _embeddings is None:
        _embeddings = clip.embed_with_prompt_ensemble(
            clip.load_model(), TAG_LABELS, PROMPT_TEMPLATES
        )
    return _embeddings


def tag_file(
    filename: Path,
    top_k: int = DEFAULT_TOP_K,
    threshold: float | None = None,
) -> list[tuple[str, float]]:
    """Classifies an image with the CLIP vision model into ranked tags.

    The image is embedded with CLIP and compared against every candidate tag
    embedding; each tag is scored independently (see ``_confidences``), so
    several tags can be confident at once.

    Args:
        filename: Path of the image to tag.
        top_k: Maximum number of tags to return, descending by confidence.
        threshold: Tags with a confidence below this value are dropped from the
            result. If None, no filtering happens.

    Returns:
        A list of ``(tag, confidence)`` tuples, descending by confidence and
        filtered to tags whose confidence is at least ``threshold``.
    """
    from wpsrt.errors import SkipUnsupportedImage

    try:
        with Image.open(filename) as image:
            rgb_image = image.convert("RGB")
    except (UnidentifiedImageError, OSError):
        logger.warning("Skipping unsupported file: %s", filename)
        raise SkipUnsupportedImage from None

    from sentence_transformers import util

    model = clip.load_model()
    embeddings = _get_tag_embeddings()
    with torch.inference_mode():
        img = model.encode(
            _views(rgb_image),
            convert_to_tensor=True,
            normalize_embeddings=True,
            device=str(get_torch_device()),
        )
        # Max over views: a tag visible in any region counts.
        cos_scores = util.cos_sim(img, embeddings).max(dim=0).values
    scores = _confidences(cos_scores)
    top_indices = scores.argsort(descending=True)[:top_k]
    tags = [
        (TAG_LABELS[int(index)], float(scores[index]))
        for index in top_indices
        if float(scores[index]) >= MIN_TAG_CONFIDENCE
    ]
    if threshold is not None:
        tags = [
            (tag, confidence) for tag, confidence in tags if confidence >= threshold
        ]
    return tags
