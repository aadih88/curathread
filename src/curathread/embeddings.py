"""Multi-provider 384-dim L2-normalized embeddings with deterministic offline pharma-semantic fallback."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.request
from typing import Sequence

EMBEDDING_DIM = 384

# Domain synonym clusters so offline deterministic vectors align semantically
_PHARMA_SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("nausea", "vomiting", "gi", "gastrointestinal", "tolerability", "diarrhea", "side effect", "adverse"),
    ("discontinuation", "dropout", "dropouts", "stopped", "discontinue", "withdrawal"),
    ("shortage", "supply", "manufacturing", "capacity", "catalent", "vial", "cogs", "cmc"),
    ("ceo", "chief executive", "president", "leadership", "executive", "cso", "cmo", "appointed", "stepped down"),
    ("mash", "nash", "liver", "fibrosis", "steatohepatitis", "mri-pdff", "hepatology", "synergy-nash", "liverage"),
    ("obesity", "weight loss", "weight reduction", "bmi", "body weight", "surmount", "step-1", "maritime"),
    ("oral", "tablet", "pill", "small molecule", "needle-free", "oasis", "orforglipron", "ct-101", "aleniglipron"),
    ("monthly", "weekly", "subcutaneous", "subq", "injectable", "dosing", "titration", "escalation"),
    ("cardiovascular", "mace", "heart", "select", "cv", "cardiometabolic"),
    ("phase 1", "phase 2", "phase 2a", "phase 2b", "phase 3", "approved", "marketed", "initiated", "registration"),
    ("sales", "revenue", "commercial", "uptake", "formulary", "payer", "tam", "billion"),
    ("glp-1", "gip", "glucagon", "amylin", "dual agonist", "triple agonist", "antagonist"),
)


def _l2_normalize(vec: Sequence[float], dim: int = EMBEDDING_DIM) -> list[float]:
    """Pad or truncate to `dim` and L2-normalize."""
    out = [float(x) for x in vec[:dim]]
    if len(out) < dim:
        out.extend([0.0] * (dim - len(out)))
    norm = math.sqrt(sum(x * x for x in out))
    if norm == 0.0:
        out[0] = 1.0
        return out
    return [x / norm for x in out]


def _ollama_embed(text: str, model: str, base_url: str) -> list[float] | None:
    url = f"{base_url.rstrip('/')}/api/embeddings"
    payload = {"model": model, "prompt": text}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        vec = data.get("embedding")
        if isinstance(vec, list) and vec:
            return _l2_normalize(vec)
    except Exception:
        return None
    return None


def _gemini_embed(text: str, api_key: str) -> list[float] | None:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/text-embedding-004:embedContent?key={api_key}"
    payload = {
        "model": "models/text-embedding-004",
        "content": {"parts": [{"text": text}]},
        "outputDimensionality": EMBEDDING_DIM,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        vec = data.get("embedding", {}).get("values")
        if isinstance(vec, list) and vec:
            return _l2_normalize(vec)
    except Exception:
        return None
    return None


def _openai_embed(text: str, api_key: str) -> list[float] | None:
    url = "https://api.openai.com/v1/embeddings"
    payload = {
        "model": "text-embedding-3-small",
        "input": text,
        "dimensions": EMBEDDING_DIM,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        vec = data["data"][0]["embedding"]
        if isinstance(vec, list) and vec:
            return _l2_normalize(vec)
    except Exception:
        return None
    return None


def _hash_feature(feature: str, weight: float, vec: list[float]) -> None:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    idx = int.from_bytes(digest[:4], "little") % EMBEDDING_DIM
    sign = 1.0 if (digest[4] & 1) == 0 else -1.0
    vec[idx] += sign * weight


def deterministic_embed(text: str) -> list[float]:
    """Generate a deterministic 384-dim L2-normalized semantic n-gram + pharma-synonym vector."""
    vec = [0.0] * EMBEDDING_DIM
    lower = text.lower()
    tokens = re.findall(r"[a-z0-9\-]+", lower)

    # 1. Word unigrams & bigrams
    for tok in tokens:
        _hash_feature(f"w:{tok}", 1.0, vec)
    for i in range(len(tokens) - 1):
        _hash_feature(f"b:{tokens[i]}_{tokens[i + 1]}", 1.2, vec)

    # 2. Character 3-grams for morphological robustness
    for tok in tokens:
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                _hash_feature(f"c3:{tok[i:i + 3]}", 0.35, vec)

    # 3. Pharma-domain synonym cluster concepts (higher weight)
    for cluster_idx, terms in enumerate(_PHARMA_SYNONYM_GROUPS):
        hits = sum(1 for term in terms if term in lower)
        if hits:
            _hash_feature(f"pharma_cluster:{cluster_idx}", 2.2 * min(hits, 3), vec)

    return _l2_normalize(vec)


def embed_text(text: str) -> list[float]:
    """Embed text into a 384-dim L2-normalized vector using configured provider or offline fallback."""
    if not text or not text.strip():
        return _l2_normalize([1.0])

    if ollama_model := os.environ.get("OLLAMA_EMBED_MODEL"):
        base_url = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
        if vec := _ollama_embed(text, ollama_model, base_url):
            return vec

    if gemini_key := os.environ.get("GEMINI_API_KEY"):
        if vec := _gemini_embed(text, gemini_key):
            return vec

    if openai_key := os.environ.get("OPENAI_API_KEY"):
        if vec := _openai_embed(text, openai_key):
            return vec

    return deterministic_embed(text)
