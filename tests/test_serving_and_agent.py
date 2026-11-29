"""Contract tests for Lab 4 (serving, monitoring, manifests) and Lab 5 (the agent loop).

No cluster, no database, no LLM: the agent is driven by a scripted fake model, so the
budget, the allowlist and the duplicate guard are tested as code, not as model behaviour.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

from newsflow.dataset import FEATURE_COLUMNS, PRIOR_COLUMNS

ROOT = Path(__file__).resolve().parents[1]


# --- Lab 4: the request → frame contract ------------------------------------------------
def test_request_frame_has_the_training_columns_in_order():
    from newsflow.serving.features import Article, to_frame

    frame = to_frame(Article(headline="Lakers Beat Celtics", published_at=date(2022, 9, 19)))
    assert list(frame.columns) == FEATURE_COLUMNS
    row = frame.iloc[0]
    assert row["publish_dow"] == 0  # 2022-09-19 is a Monday; the pipeline wrote Monday = 0
    assert row["publish_month"] == 9
    assert not row["has_dek"]  # no dek is the explicit NO_DEK state, not an empty string
    assert row[PRIOR_COLUMNS].sum() == 0  # no author history → the zero vector


def test_a_prior_of_the_wrong_length_is_refused_at_the_boundary():
    from pydantic import ValidationError

    from newsflow.serving.features import Article

    with pytest.raises(ValidationError):
        Article(headline="x", author_desk_prior=[0.1, 0.2])


def test_a_model_trained_on_other_columns_is_never_ready():
    from newsflow.serving.features import assert_matches_signature

    assert_matches_signature(FEATURE_COLUMNS)
    with pytest.raises(RuntimeError):
        assert_matches_signature([*FEATURE_COLUMNS, "link"])


def test_the_injected_shift_touches_exactly_the_documented_fraction():
    from newsflow.monitoring.replay import apply_shift

    batch = pd.DataFrame({"dek": ["a dek"] * 300, "headline_norm": ["h"] * 300})
    shifted = apply_shift(batch, "dek_outage", 0.4, seed=1)
    assert shifted["dek"].isna().sum() == 120
    assert apply_shift(batch, "none", 0.4, seed=1)["dek"].notna().all()


def test_every_monitored_column_has_a_named_test():
    from newsflow.monitoring import columns

    assert set(columns.METHOD) == set(columns.MONITORED)
    assert columns.METHOD["has_dek"] == "z"


# --- Lab 4: the manifests ---------------------------------------------------------------
def _k8s_docs():
    for path in (ROOT / "k8s").rglob("*.yaml"):
        if path.name == "kustomization.yaml" or "grafana-" in path.name:
            continue
        yield from (d for d in yaml.safe_load_all(path.read_text()) if d)


def _containers(doc):
    spec = doc.get("spec", {})
    template = spec.get("template") or spec.get("jobTemplate", {}).get("spec", {}).get("template")
    return (template or {}).get("spec", {}).get("containers", [])


def test_own_images_are_tagged_with_the_commit_and_never_pulled():
    own = [c for d in _k8s_docs() for c in _containers(d) if c["image"].startswith("newsflow-")]
    assert own, "no newsflow images found in k8s/"
    for container in own:
        assert container["image"].endswith(":COMMIT"), container["image"]
        assert container["imagePullPolicy"] == "Never"


def test_both_services_have_readiness_and_liveness_on_different_endpoints():
    for doc in _k8s_docs():
        if doc.get("kind") == "Deployment" and doc["metadata"]["name"] in {
            "ml-service",
            "llm-service",
        }:
            (container,) = _containers(doc)
            assert container["readinessProbe"]["httpGet"]["path"] == "/readyz"
            assert container["livenessProbe"]["httpGet"]["path"] == "/healthz"


def test_no_secret_value_is_committed_in_the_manifests():
    for doc in _k8s_docs():
        assert doc.get("kind") != "Secret"
    assert "PASSWORD" not in (ROOT / "k8s" / "config.env").read_text().upper()


def test_the_drift_alert_routes_to_a_person_and_to_the_retrain_hook():
    rules = yaml.safe_load((ROOT / "k8s/monitoring/alert-rules.yml").read_text())
    alerts = {r["alert"]: r for g in rules["groups"] for r in g["rules"]}
    dek = alerts["NewsflowDekDrift"]
    assert "1e-4" in dek["expr"] and dek["labels"]["action"] == "retrain"
    am = yaml.safe_load((ROOT / "k8s/monitoring/alertmanager.yml").read_text())
    receivers = {r["name"] for r in am["receivers"]}
    assert {"ml-on-duty-email", "retrain-trigger"} <= receivers


# --- Lab 5: the agent loop, driven by a scripted model ------------------------------------
def _response(*, content=None, calls=()):
    tool_calls = [
        SimpleNamespace(id=f"c{i}", function=SimpleNamespace(name=n, arguments=json.dumps(a)))
        for i, (n, a) in enumerate(calls)
    ]
    message = SimpleNamespace(content=content, tool_calls=tool_calls or None)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="tool_calls" if calls else "stop")],
        usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=20),
    )


class _ScriptedModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **_):
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


class _Tools:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []
        self.drafts = []

    def implementation(self, name):
        def run(**kwargs):
            self.calls.append((name, kwargs))
            if self.fail:
                return {"error": "503 (injected)", "transient": True}
            return {"category": "SPORTS", "confidence": 0.9, "abstain": False}

        return run if name in {"predict", "retrieve", "draft_note"} else None


def _agent(responses, tmp_path, fail=False):
    from newsflow.agent import config
    from newsflow.agent.loop import Agent

    tools = _Tools(fail)
    agent = Agent(config.load(), client=_ScriptedModel(responses), toolbox=tools)
    return agent, tools, tmp_path


def test_a_tool_outside_the_allowlist_is_refused_in_code(tmp_path):
    agent, tools, out = _agent(
        [
            _response(calls=[("promote_model", {"version": "3"})]),
            _response(content="REFUSED: a person approves promotions."),
        ],
        tmp_path,
    )
    result = agent.run("promote v3", traces_dir=out, run_id="t")
    assert result.stop_reason == "refused"
    assert result.refused_tools == ["promote_model"] and tools.calls == []
    events = [json.loads(line) for line in (out / "t.jsonl").read_text().splitlines()]
    assert [e["event"] for e in events] == [
        "run_start",
        "llm_call",
        "tool_call",
        "llm_call",
        "run_end",
    ]
    assert events[2]["status"] == "refused"


def test_the_budget_stops_a_failing_tool_with_a_stated_reason(tmp_path):
    agent, tools, out = _agent(
        [_response(calls=[("predict", {"headline": "x"})])], tmp_path, fail=True
    )
    result = agent.run("classify x", traces_dir=out, run_id="b")
    assert result.stop_reason == "budget_exhausted"
    assert result.steps == agent.cfg.budget == len(tools.calls)
    assert "step budget" in result.reply and "503" in result.reply


def test_a_repeated_successful_call_is_not_executed_twice(tmp_path):
    same = ("retrieve", {"query": "storms"})
    agent, tools, out = _agent(
        [
            _response(calls=[same]),
            _response(calls=[same]),
            _response(content="ANSWER: ENVIRONMENT"),
        ],
        tmp_path,
    )
    result = agent.run("storms?", traces_dir=out, run_id="d")
    assert len(tools.calls) == 1
    assert [c["status"] for c in result.tool_calls] == ["ok", "duplicate"]
    assert result.stop_reason == "answered"


def test_reply_labels_and_recovered_tool_calls():
    from newsflow.agent.loop import _calls_in_text, _status_of

    assert _status_of("Based on the guide... ANSWER: SPORTS") == "answered"
    assert _status_of("REFUSED: needs the editorial lead") == "refused"
    assert _status_of("no label at all") == "answered"
    good = '<tool_call>\n{"name": "predict", "arguments": {"headline": "x"}}\n</tool_call>'
    text = good + "\n<tool_call>broken"
    (call,) = _calls_in_text(text)
    assert call["tool"] == "predict" and json.loads(call["arguments"]) == {"headline": "x"}


def test_every_eval_task_has_a_scripted_pass_criterion():
    tasks = [
        json.loads(line) for line in (ROOT / "eval/agent_tasks.jsonl").read_text().splitlines()
    ]
    assert len(tasks) >= 10
    assert any(t["kind"] == "refuse" for t in tasks)
    for task in tasks:
        assert task["expect_status"], task["id"]
