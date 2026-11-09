"""Contract tests for the LLM assist — conf/llm.yaml, the prompts, the guide, the eval set.

Like test_contracts.py, none of these needs the database, the GPU or the model: they
check that the files the assist is configured by agree with each other and with the
code, so a broken contract fails on push rather than an hour into a sweep.
"""

from __future__ import annotations

import json

import pytest

from newsflow.llm import corpus, evalset, prompts, settings
from newsflow.taxonomy import serving_categories

CFG = settings.load()


class TestConfig:
    def test_every_setting_the_code_reads_is_present(self):
        required = {
            "llm": {"base_url", "model", "api_key_env", "temperature", "max_tokens", "seed"},
            "retrieval": {
                "embedding_model",
                "embedding_dim",
                "chunk_size",
                "chunk_overlap",
                "top_k",
                "top_k_precedents",
                "precedents_per_category",
                "precedents_from",
                "precedents_until",
            },
            "prompts": {"zeroshot", "rag", "judge"},
            "evaluation": {"evalset", "holdout_from", "tau", "per_category", "experiment"},
            "cost": {
                "electricity_usd_per_kwh",
                "api_usd_per_mtok_in",
                "api_usd_per_mtok_out",
                "monthly_calls",
                "monthly_budget_usd",
            },
        }
        for section, keys in required.items():
            assert keys <= set(CFG[section]), f"{section} is missing {keys - set(CFG[section])}"

    def test_no_secret_is_written_in_the_config(self):
        # Only the NAME of the variable that holds a key lives here (design 6.4).
        text = settings.LLM_CONF_PATH.read_text(encoding="utf-8").lower()
        assert "sk-" not in text and "api_key:" not in text

    def test_precedents_end_before_the_holdout_begins(self):
        # An evaluation article must never be able to retrieve itself.
        assert CFG["retrieval"]["precedents_until"] <= CFG["evaluation"]["holdout_from"]

    def test_an_override_changes_the_rag_config_version(self):
        other = settings.load(["retrieval.chunk_size=64"])
        assert settings.rag_config_version(other) != settings.rag_config_version(CFG)
        assert other["retrieval"]["chunk_size"] == 64

    def test_an_override_of_an_unknown_key_fails(self):
        with pytest.raises(KeyError):
            settings.load(["retrieval.chunk_sise=64"])


class TestPrompts:
    @pytest.mark.parametrize("name", ["zeroshot", "rag", "judge"])
    def test_every_prompt_parses_and_hashes(self, name):
        prompt = prompts.load(CFG["prompts"][name])
        assert prompt.system and len(prompt.sha256) == 64

    @pytest.mark.parametrize(
        ("name", "placeholders"),
        [
            ("zeroshot", {"categories", "headline", "dek"}),
            ("rag", {"categories", "guide", "precedents", "headline", "dek"}),
            ("judge", {"context", "headline", "dek", "category", "reason"}),
        ],
    )
    def test_placeholders_are_exactly_what_the_code_fills(self, name, placeholders):
        # Across BOTH messages: a placeholder left in the system part once reached the
        # model as the literal text "$categories" before this test existed.
        assert prompts.load(CFG["prompts"][name]).placeholders() == placeholders


class TestGuide:
    def test_every_serving_category_has_exactly_one_page(self):
        categories = [category for _, category, _ in corpus.guide_pages()]
        assert sorted(categories) == sorted(serving_categories())

    def test_chunking_covers_every_word_and_respects_the_size(self):
        text = " ".join(f"w{i}" for i in range(300))
        windows = corpus.chunk_words(text, size=64, overlap=16)
        assert all(len(w.split()) <= 64 for w in windows)
        assert windows[0].split()[-16:] == windows[1].split()[:16]
        assert {w for window in windows for w in window.split()} == set(text.split())

    def test_chunks_are_deterministic(self):
        assert corpus.guide_chunks(CFG) == corpus.guide_chunks(CFG)


class TestEvalset:
    ITEMS = [
        json.loads(line)
        for line in settings.resolve(CFG["evaluation"]["evalset"]).read_text().splitlines()
    ]

    def test_at_least_thirty_questions_covering_every_category(self):
        assert len(self.ITEMS) >= 30
        assert {i["reference_answer"] for i in self.ITEMS} == set(serving_categories())

    def test_every_relevant_document_exists(self):
        pages = {doc_id for doc_id, _, _ in corpus.guide_pages()}
        for item in self.ITEMS:
            assert set(item["relevant_doc_ids"]) <= pages, item["qid"]

    def test_questions_come_from_the_holdout_and_the_abstained_slice(self):
        for item in self.ITEMS:
            assert item["published"] >= CFG["evaluation"]["holdout_from"]
            assert item["champion_confidence"] < CFG["evaluation"]["tau"]

    def test_no_question_quotes_the_document_it_points_at(self):
        pages = {doc_id: body for doc_id, _, body in corpus.guide_pages()}
        for item in self.ITEMS:
            text = corpus.article_text(item["headline"], item["dek"])
            for doc in item["relevant_doc_ids"]:
                assert not evalset.quotes_guide(text, pages[doc]), item["qid"]
