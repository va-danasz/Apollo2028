"""Every step together, from a raw export to the checked report, without starting the program."""

from apollo_debrief.issues import IssueCode
from apollo_debrief.llm.client import LlmError
from apollo_debrief.pipeline import run_pipeline
from apollo_debrief.settings import Configs
from builders import codes, make_catalog, make_config, make_rules, make_schema, raw_action, raw_export, raw_team, rule
from mock_llm import MockLlm

# Alpha started late, Beta did not. The unknown action type gives a warning in the Load step.
RAW = raw_export(raw_team("Alpha", {"hire_doctor": [raw_action(40)]}),
                 raw_team("Beta", {"buy_helicopter": [raw_action(2)]}))


def configs(template="{team} started on day {first_decision_day}.") -> Configs:
    # general questions without a number: the Validation step would report it
    return Configs(config=make_config(general=("How?", "When?", "Who?")), schema_map=make_schema(), catalog=make_catalog(),
                   rules=make_rules(late=rule("first_decision", template=template)))


def opening(result) -> list[str]:
    return [s.text for s in result.report.sections[0].statements]


def test_without_an_llm_the_report_has_template_sentences():
    result = run_pipeline(RAW, configs())
    assert [t.name for t in result.session.teams] == [t.team for t in result.features.teams] == ["Alpha", "Beta"]
    assert [f.teams for f in result.facts.facts] == [("Alpha",)]
    assert opening(result) == ["Alpha started on day 40."]
    assert result.rephrased is None
    assert codes(result.issues) == [IssueCode.UNKNOWN_ACTION_TYPE]


def test_the_final_report_is_the_one_phrased_by_the_llm():
    result = run_pipeline(RAW, configs(), MockLlm("On day 40, Alpha started."))
    assert opening(result) == ["On day 40, Alpha started."]
    assert result.report is result.rephrased.report
    assert (result.rephrased.accepted, result.rephrased.total) == (1, 1)


def test_issues_of_every_step_in_order():
    # the LLM does not answer (3 attempts), so the template sentence stays, and that has a banned word
    llm = MockLlm(*[LlmError("down")] * 3)
    result = run_pipeline(RAW, configs("{team} was the best, on day {first_decision_day}."), llm)
    assert opening(result) == ["Alpha was the best, on day 40."]
    assert codes(result.issues) == [IssueCode.UNKNOWN_ACTION_TYPE, IssueCode.LLM_UNAVAILABLE,
                                    IssueCode.REPORT_BANNED_PHRASE]
