"""
CLIP-based visual embedding engine for RecallQ.

Responsibilities:
- Load the OpenCLIP model lazily.
- Generate normalized image embeddings.
- Generate normalized text embeddings.
- Calculate cosine similarity between embeddings.

The original OCR and TF-IDF search engines remain independent.
"""

import logging
from functools import lru_cache
from pathlib import Path
from typing import Union

import torch
import open_clip
from PIL import Image


logger = logging.getLogger(__name__)

MODEL_NAME = "ViT-B-32"
PRETRAINED = "laion2b_s34b_b79k"
DEVICE = "cpu"
EMBEDDING_DIMENSION = 512


@lru_cache(maxsize=1)
def _load_model():
    """Load and cache the CLIP model only when first required."""

    logger.info("Loading OpenCLIP model: %s", MODEL_NAME)

    model, _, preprocess = open_clip.create_model_and_transforms(
        MODEL_NAME,
        pretrained=PRETRAINED,
        device=DEVICE,
    )

    model.eval()

    logger.info("OpenCLIP model loaded successfully.")

    return model, preprocess


def _normalize_embedding(embedding: torch.Tensor) -> torch.Tensor:
    """Normalize an embedding for cosine similarity."""

    return embedding / embedding.norm(dim=-1, keepdim=True).clamp(min=1e-12)


def generate_image_embedding(
    image_path: Union[str, Path],
) -> list[float]:
    """
    Generate a normalized visual embedding for an image.

    The image is opened temporarily and is not stored by this module.
    """

    path = Path(image_path)

    if not path.is_file():
        raise FileNotFoundError(f"Image not found: {path}")

    model, preprocess = _load_model()

    with Image.open(path) as image:
        image = image.convert("RGB")
        image_tensor = preprocess(image).unsqueeze(0).to(DEVICE)

    with torch.inference_mode():
        embedding = model.encode_image(image_tensor)
        embedding = _normalize_embedding(embedding)

    result = embedding.squeeze(0).cpu().tolist()

    if len(result) != EMBEDDING_DIMENSION:
        raise ValueError(
            f"Unexpected image embedding dimension: {len(result)}"
        )

    return result


def generate_text_embedding(text: str) -> list[float]:
    """
    Generate a normalized text embedding for natural-language queries.
    """

    if not isinstance(text, str) or not text.strip():
        raise ValueError("Search text cannot be empty.")

    model, _ = _load_model()

    tokens = open_clip.tokenize([text.strip()]).to(DEVICE)

    with torch.inference_mode():
        embedding = model.encode_text(tokens)
        embedding = _normalize_embedding(embedding)

    result = embedding.squeeze(0).cpu().tolist()

    if len(result) != EMBEDDING_DIMENSION:
        raise ValueError(
            f"Unexpected text embedding dimension: {len(result)}"
        )

    return result


def cosine_similarity(
    embedding_a: list[float],
    embedding_b: list[float],
) -> float:
    """Calculate cosine similarity between two embeddings."""

    if len(embedding_a) != EMBEDDING_DIMENSION:
        raise ValueError("First embedding has an invalid dimension.")

    if len(embedding_b) != EMBEDDING_DIMENSION:
        raise ValueError("Second embedding has an invalid dimension.")

    tensor_a = torch.tensor(embedding_a, dtype=torch.float32)
    tensor_b = torch.tensor(embedding_b, dtype=torch.float32)

    return torch.nn.functional.cosine_similarity(
        tensor_a.unsqueeze(0),
        tensor_b.unsqueeze(0),
    ).item()
