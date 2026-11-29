"""A CMS draft → the one-row frame the registered model was trained on.

The serving side of conf/features.yaml. Every derived value goes through the same
functions the pipeline used (`newsflow.text`), so a feature can only differ between
training and serving if the request differs — never because two copies of a transform
drifted apart. The column list comes from `newsflow.dataset`, and the ML service
checks it against the registered model's signature at load time, so a model trained
on other columns is never ready rather than wrong.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pandas as pd
from pydantic import BaseModel, Field, field_validator

from newsflow.dataset import (
    CATEGORICAL_COLUMNS,
    FEATURE_COLUMNS,
    NUMERIC_COLUMNS,
    PRIOR_COLUMNS,
    TEXT_COLUMN,
)
from newsflow.text import NO_DEK, model_text, normalise, normalise_dek, word_count


class Article(BaseModel):
    """What the CMS sends when a draft is ready to be filed.

    `author_desk_prior` and `author_seen_count` are the two values whose serving
    source is the online feature store (conf/features.yaml). A caller without them
    sends nothing, and the article is scored as an author with no trusted history —
    the zero vector the pipeline itself writes below five previous articles.
    """

    headline: str = Field(min_length=1, max_length=1000)
    dek: str | None = Field(default=None, max_length=4000)
    published_at: date | datetime | None = None
    article_id: str | None = Field(default=None, max_length=200)
    author_seen_count: int = Field(default=0, ge=0)
    author_desk_prior: list[float] | None = None

    @field_validator("author_desk_prior")
    @classmethod
    def _seventeen(cls, value: list[float] | None) -> list[float] | None:
        if value is not None and len(value) != len(PRIOR_COLUMNS):
            raise ValueError(f"author_desk_prior must have {len(PRIOR_COLUMNS)} values")
        return value


def to_frame(article: Article) -> pd.DataFrame:
    """One row, the training frame's columns, in the training frame's order."""
    headline_norm = normalise(article.headline)
    dek_norm = normalise_dek(article.dek)
    published = article.published_at or datetime.now(UTC)
    prior = article.author_desk_prior or [0.0] * len(PRIOR_COLUMNS)
    row: dict[str, object] = {
        TEXT_COLUMN: model_text(headline_norm, dek_norm),
        "text_len_words": word_count(headline_norm, dek_norm),
        "author_seen_count": article.author_seen_count,
        # Python's weekday(): Monday = 0, which is what the pipeline wrote.
        "publish_dow": published.weekday(),
        "publish_month": published.month,
        "has_dek": dek_norm != NO_DEK,
    }
    row.update(dict(zip(PRIOR_COLUMNS, prior, strict=True)))
    frame = pd.DataFrame([row])
    frame[PRIOR_COLUMNS] = frame[PRIOR_COLUMNS].astype("float32")
    frame[NUMERIC_COLUMNS] = frame[NUMERIC_COLUMNS].astype("int32")
    frame["publish_dow"] = frame["publish_dow"].astype("int16")
    frame["publish_month"] = frame["publish_month"].astype("int16")
    return frame[FEATURE_COLUMNS]


def assert_matches_signature(input_names: list[str]) -> None:
    """Refuse a model whose signature names other columns than this module builds."""
    if list(input_names) != FEATURE_COLUMNS:
        missing = sorted(set(input_names) - set(FEATURE_COLUMNS))
        extra = sorted(set(FEATURE_COLUMNS) - set(input_names))
        raise RuntimeError(
            f"the registered model expects other columns: missing here {missing}, "
            f"unknown to the model {extra}"
        )


__all__ = ["CATEGORICAL_COLUMNS", "Article", "assert_matches_signature", "to_frame"]
