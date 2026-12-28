"""The whole Report step: from the facts of a session to a report."""

from apollo_debrief.features.compute import compute_features
from apollo_debrief.models import Section, SessionFacts
from apollo_debrief.report.build import build_report
from apollo_debrief.rules.evaluate import evaluate_rules
from builders import action, make_catalog, make_config, make_rules, rule, session, team


def test_build_report_from_a_session():
    rules = make_rules(late=rule("first_decision", template="{team} started on day {first_decision_day}."))
    s = session(team("A", action(30)), team("B", action(50)), team("C", action(40)))
    config = make_config(max_facts_per_section=2)
    facts = evaluate_rules(compute_features(s, make_catalog(), config), rules, make_catalog())
    report = build_report(facts, rules, config.report)

    assert [x.section for x in report.sections] == list(Section)
    opening = report.sections[0].statements
    assert [x.text for x in opening] == ["B started on day 50.", "C started on day 40."]
    assert opening[0].fact == facts.facts[0]
    assert all(x.statements == [] for x in report.sections[1:])
    assert [q.text for q in report.questions] == ["G1?", "G2?", "G3?"]  # the rule has no question


def test_build_report_asks_only_about_facts_in_the_report():
    rules = make_rules(late=rule("first_decision", importance=5, template="{team}"),
                       quiet=rule(section="opening", question="{team}?"))
    s = session(team("A", action(30), action(60)), team("B", action(1), action(40)))
    config = make_config(max_facts_per_section=1)
    facts = evaluate_rules(compute_features(s, make_catalog(), config), rules, make_catalog())
    assert {f.rule_id for f in facts.facts} == {"late", "quiet"}
    assert [q.text for q in build_report(facts, rules, config.report).questions] == ["G1?", "G2?", "G3?"]


def test_build_report_without_facts():
    report = build_report(SessionFacts(facts=[], issues=[]), make_rules(), make_config().report)
    assert [x.section for x in report.sections] == list(Section)


def test_topic_of_a_rule_is_limited_also_for_its_groups():
    group = {"min_overlap": 0.5, "min_common_days": 20, "template": "{teams}"}
    rules = make_rules(quiet=rule(template="{team}", topic="quiet", section="opening", group=group),
                       busy=rule("busy_period", template="{team} busy", section="opening", importance=1))
    s = session(team("A", action(1), action(100)), team("B", action(1), action(100)),
                team("C", action(1), action(40), action(200), action(201), action(202)))
    for limits in ({}, {"quiet": 1}):
        config = make_config(max_per_topic=limits)
        facts = evaluate_rules(compute_features(s, make_catalog(), config), rules, make_catalog())
        assert {f.topic for f in facts.facts if f.rule_id == "quiet"} == {"quiet"}
        texts = [x.text for x in build_report(facts, rules, config.report).sections[0].statements]
        assert texts == ["A and B", "C busy" if limits else "C"]
