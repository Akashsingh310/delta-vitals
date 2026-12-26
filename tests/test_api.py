import json
import sys
from pathlib import Path

import pytest

from delta_vitals import diagnose
from delta_vitals.api import suggest_sql

sys.path.insert(0, str(Path(__file__).parents[1] / "examples"))
from demo_offline import DemoSpark, Frame  # noqa: E402


def test_diagnose_table():
    result = diagnose("main.sales.events", spark=DemoSpark())
    sql = [s["sql"] for s in result["suggested_sql"]]
    assert sql[0] == "OPTIMIZE `main`.`sales`.`events`;" and len(sql) == 2


def test_diagnose_schema():
    result = diagnose("main.sales", spark=DemoSpark())
    assert all("suggested_sql" in t for t in result["tables"])


def test_repr_is_a_full_report():
    for target in ("main.sales.events", "main.sales"):
        text = repr(diagnose(target, spark=DemoSpark()))
        assert "Average file" in text and "Suggested SQL (not executed)" in text


class AiSpark(DemoSpark):
    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    def sql(self, query, args=None):
        if "ai_gen" not in query:
            return super().sql(query, args)
        self.prompts.append(args["p"])
        return Frame([{"answer": self.answer}])


def test_ai_advice_is_shown_without_names():
    answer = {"summary": "Looks fine", "likely_causes": [], "evidence_for_each_cause": [],
              "recommended_checks": [], "suggested_actions": [], "risks_and_tradeoffs": [],
              "uncertainty": "low"}
    spark = AiSpark("Here you go: " + json.dumps(answer))
    assert "Looks fine" in repr(diagnose("main.sales.events", spark=spark, ai=True))
    assert "main.sales" not in spark.prompts[0]


def test_bad_ai_reply_keeps_report():
    text = repr(diagnose("main.sales.events", spark=AiSpark("nope"), ai=True))
    assert "AI explanation unavailable" in text and "Average file" in text


def test_no_ai_call_by_default():
    spark = AiSpark("x")
    diagnose("main.sales.events", spark=spark)
    assert not spark.prompts


def test_endpoint_uses_ai_query():
    class Spy(AiSpark):
        def sql(self, query, args=None):
            if "ai_query" in query:
                self.prompts.append(query)
                return Frame([{"answer": self.answer}])
            return super().sql(query, args)

    spy = Spy("nope")
    diagnose("main.sales.events", spark=spy, endpoint="my-model")
    assert spy.prompts == ["SELECT ai_query('my-model', :p) AS answer"]
    with pytest.raises(ValueError):
        diagnose("main.sales.events", spark=spy, endpoint="x') --")


def test_suggested_sql_for_every_recommendation():
    expected = {"VACUUM_RECOMMENDED": "VACUUM `c`.`s`.`t` DRY RUN;",
                "CLUSTERING_NOT_MAINTAINED": "OPTIMIZE `c`.`s`.`t`;",
                "SHORT_VACUUM_RETENTION": "interval 7 days",
                "LIQUID_CLUSTERING_CANDIDATE": "CLUSTER BY (<columns>)",
                "DELETION_VECTORS_OFF": "delta.enableDeletionVectors"}
    for code, sql in expected.items():
        suggestions = suggest_sql({"findings": [{"code": code}]}, "c.s.t")
        assert len(suggestions) == 1 and sql in suggestions[0]["sql"]
