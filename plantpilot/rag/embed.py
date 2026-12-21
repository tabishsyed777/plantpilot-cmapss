"""Dense embedding backend.

The reference deployment uses a purely local, dependency-light embedding:
TF-IDF (word 1-2 grams) followed by truncated SVD, L2-normalised.  It behaves
like a small semantic encoder for a domain corpus and needs no model download.
Any object exposing ``fit_transform``/``transform`` can be swapped in.
"""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import Normalizer


class Embedder:
    def __init__(self, n_components: int = 128, seed: int = 42):
        self.n_components = n_components
        self.seed = seed
        self.pipeline: Pipeline | None = None
        self._svd_components = n_components

    def _build(self, n_texts: int, n_features: int) -> Pipeline:
        components = max(2, min(self.n_components, n_texts - 1, n_features - 1))
        self._svd_components = components
        return Pipeline(
            [
                ("tfidf", TfidfVectorizer(
                    ngram_range=(1, 2), sublinear_tf=True, stop_words="english",
                    min_df=1, max_features=20_000,
                )),
                ("svd", TruncatedSVD(n_components=components, random_state=self.seed)),
                ("norm", Normalizer(copy=False)),
            ]
        )

    def fit(self, texts: list[str]) -> Embedder:
        self.pipeline = self._build(len(texts), 20_000)
        self.pipeline.fit(texts)
        return self

    def transform(self, texts: list[str]) -> np.ndarray:
        assert self.pipeline is not None, "embedder not fitted"
        return np.asarray(self.pipeline.transform(texts), dtype=np.float32)

    def fit_transform(self, texts: list[str]) -> np.ndarray:
        self.pipeline = self._build(len(texts), 20_000)
        return np.asarray(self.pipeline.fit_transform(texts), dtype=np.float32)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {"pipeline": self.pipeline, "n_components": self.n_components,
             "seed": self.seed},
            path,
        )

    @classmethod
    def load(cls, path: Path) -> Embedder:
        payload = joblib.load(path)
        embedder = cls(payload["n_components"], payload["seed"])
        embedder.pipeline = payload["pipeline"]
        return embedder
