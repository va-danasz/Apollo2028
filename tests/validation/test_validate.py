"""The Validation step: structure, team names, numbers and banned phrases."""

import pytest
from pydantic import ValidationError

from apollo_debrief.config_models import ValidationConfig
from apollo_debrief.issues import IssueCode, Severity
from apollo_debrief.models import Fact, Question, Report, ReportSection, Section, Statement
from apollo_debrief.validation.validate import check_rephrased, check_text, validate_report
from builders import codes, make_config

NAME, NUMBER, BANNED = IssueCode.REPORT_TEAM_NAME, IssueCode.REPORT_NUMBER, IssueCode.REPORT_BANNED_PHRASE
TEAMS = ["Ash", "Ashford Hospital", "Team 7", "Best Care", "*Stars*"]
BANNED_PHRASES = ["because", "due to", "best"]


def fact(*teams, evidence=None, params=None) -> Fact:
    return Fact(rule_id="r", section=Section.OPENING, teams=teams or ("Ash",), importance=3, magnitude=1,
                evidence=evidence if evidence is not None else {"day": 28, "count": 9}, params=params or {})


def problems(text, f=None, teams=TEAMS) -> list[IssueCode]:
    return [code for code, _ in check_text(text, f or fact(), teams, BANNED_PHRASES)]


# --- team names ----------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("Ash made 9 decisions.", []),
    ("Ash's first decision was on day 28.", []),
    ("The team made 9 decisions.", [NAME]),  # not named
    ("Ashford Hospital made 9 decisions.", [NAME, NAME]),  # not "Ash", and another team
    ("Ashford made 9 decisions.", [NAME]),  # "Ash" inside a word is not the team
    ("Ash and Team 7 made 9 decisions.", [NAME]),
])
def test_team_names(text, expected):
    assert problems(text) == expected


def test_fact_about_all_teams_names_no_team():
    everyone = Fact(rule_id="r", section=Section.OPENING, teams=(), all_teams=True, importance=3, magnitude=1,
                    evidence={"team_count": 5})
    assert problems("All 5 teams made a decision.", everyone) == []
    assert problems("All 5 teams, also Ash, made a decision.", everyone) == [NAME]
    assert problems("All 6 teams made a decision.", everyone) == [NUMBER]


def test_every_team_of_the_fact_must_be_named():
    pair = fact("Ash", "*Stars*")
    assert problems("Ash and *Stars* made 9 decisions.", pair) == []
    assert problems("Ash made 9 decisions.", pair) == [NAME]


def test_a_label_that_is_also_a_team_name_is_not_another_team():
    f = fact(params={"category": "Training"})
    assert problems("Ash used 9 decisions on Training.", f, teams=["Ash", "Training"]) == []


# --- numbers -------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("Ash: 9 decisions by day 28.", []),
    ("Ash: 9% by day 28, then nothing.", []),
    ("Ash: 10 decisions.", [NUMBER]),
    ("Ash: 2 decisions.", [NUMBER]),  # part of 28 is not enough
    ("Ash: 9.5 decisions.", [NUMBER]),
    ("Ash: 10, 11 and 10 again.", [NUMBER, NUMBER]),  # each listed once
])
def test_numbers(text, expected):
    assert problems(text) == expected


def test_digits_in_names_and_labels_are_not_numbers():
    assert problems("Team 7 made 9 decisions.", fact("Team 7")) == []
    f = fact(params={"non_decision_labels": "4-AIM Trends"})
    assert problems("Ash unlocked 4-AIM Trends.", f) == []
    assert problems("Ash unlocked 4 things.", f) == [NUMBER]


# --- banned phrases -----------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("Ash waited Because it could.", [BANNED]),
    ("Ash waited due to this.", [BANNED]),
    ("Ash asked for bestowed things, due Ash to.", []),  # whole words, and not across a name
])
def test_banned_phrases(text, expected):
    assert problems(text) == expected


def test_banned_word_in_a_team_name():
    assert problems("Best Care made 9 decisions.", fact("Best Care")) == []
    assert problems("Best Care made the best 9 decisions.", fact("Best Care")) == [BANNED]


def test_nothing_banned_and_no_teams():
    assert check_text("Why, because?", None, [], []) == []


def test_blank_banned_phrase_is_refused():
    with pytest.raises(ValidationError):
        ValidationConfig(banned_phrases=["because", "  "])


# --- a text that replaces a template sentence ---------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("By day 28, Ash had made 9 decisions on Training.", []),
    ("By day 28, Ash had made nine decisions on Training.", ["the number 9 is missing"]),
    ("Ash made decisions on Training.", ["the number 9 is missing", "the number 28 is missing"]),
    ("Ash made 9 decisions by day 28.", ["'Training' is missing"]),
    ("Ash made 9 decisions on Training\nby day 28.", ["it has more than one line"]),
    ("Did Ash make 9 decisions on Training by day 28?", ["it should not be a question"]),
    ("Ash made 9 of 12 decisions on Training by day 28.", ["the number 12 is not in the evidence"]),
])
def test_rephrased_text(text, expected):
    f = fact(params={"category": "Training", "unused": "Staffing"})
    found = check_rephrased("Ash made 9 decisions on Training by day 28.", text, f, TEAMS, BANNED_PHRASES, [])
    assert [problem for _, problem in found] == expected


def test_rephrased_question_stays_a_question():
    found = check_rephrased("What did Ash do?", "Tell us what Ash did.", fact(), TEAMS, BANNED_PHRASES, [])
    assert found == [(IssueCode.REPORT_STRUCTURE, "it should be a question")]


def test_digits_of_a_name_do_not_count_as_a_kept_number():
    f = fact("Team 7", evidence={"count": 7})
    found = check_rephrased("Team 7 made 7 decisions.", "Team 7 made decisions.", f, TEAMS, BANNED_PHRASES, [])
    assert found == [(NUMBER, "the number 7 is missing")]


REQUIRED = [["at least", "or more"], ["typical"]]


@pytest.mark.parametrize("original, text, expected", [
    ("Ash made at least 9 decisions.", "At least 9 decisions were made by Ash.", []),
    ("Ash made at least 9 decisions.", "Ash made 9 or more decisions.", []),  # the other way to say it
    ("Ash made at least 9 decisions.", "Ash made 9 decisions.", ["it must say 'at least' or 'or more'"]),
    ("Ash made at least 9 decisions.", "Ash made 9 decisions or moreover.", ["it must say 'at least' or 'or more'"]),
    ("Ash made 9 decisions.", "By Ash: 9 decisions.", []),  # not in the template sentence, so not needed
    ("Ash made 9 or more decisions.", "Ash made 9 decisions.", []),  # only the first phrase of a list counts there
    ("The typical share of Ash: at least 9.", "Ash: 9.", ["it must say 'at least' or 'or more'", "it must say 'typical'"]),
])
def test_required_phrases(original, text, expected):
    found = check_rephrased(original, text, fact(), TEAMS, BANNED_PHRASES, REQUIRED)
    assert [problem for _, problem in found] == expected


def test_a_name_or_label_does_not_count_as_a_required_phrase():
    f = fact("Best Care", params={"category": "Typical care"})
    found = check_rephrased("Best Care: the typical share of Typical care was 9.", "Best Care: Typical care, 9.", f,
                            TEAMS, BANNED_PHRASES, REQUIRED)
    assert [problem for _, problem in found] == ["it must say 'typical'"]


# --- general questions, empty text ------------------------------------------------------------------

def test_general_question():
    def check(text):
        return [code for code, _ in check_text(text, None, TEAMS, BANNED_PHRASES)]
    assert check("How did your team decide?") == []
    assert check("How did Ash decide in 9 days?") == [NAME, NUMBER]


@pytest.mark.parametrize("text", ["", "  \n"])
def test_empty_text(text):
    assert problems(text) == [IssueCode.REPORT_STRUCTURE]


# --- the whole report ---------------------------------------------------------------------------

def report(sections=tuple(Section), questions=3, text="Ash made 9 decisions.") -> Report:
    return Report(
        sections=[ReportSection(section=s, statements=[Statement(text=text, fact=fact())]) for s in sections],
        questions=[Question(text="How?")] * questions)


def test_valid_report():
    assert validate_report(report(), TEAMS, make_config()) == []


@pytest.mark.parametrize("bad", [
    report(sections=()), report(sections=list(Section)[:-1]), report(sections=list(Section)[::-1]),
    report(questions=2), report(questions=4),
])
def test_structure(bad):
    assert codes(validate_report(bad, TEAMS, make_config())) == [IssueCode.REPORT_STRUCTURE]


def test_message_says_where_and_what():
    bad = report(sections=list(Section))
    bad.sections[1].statements[0].text = "Ash made 12 decisions."
    bad.questions[0] = Question(text="Why was 9 the best?", fact=fact())
    issues = validate_report(bad, TEAMS, make_config())
    assert [i.message for i in issues] == [
        'Middle game: the number 12 is not in the evidence in "Ash made 12 decisions."',
        'Questions for the debrief: team \'Ash\' is not named in "Why was 9 the best?"',
        'Questions for the debrief: banned phrase \'best\' in "Why was 9 the best?"',
    ]
    assert all(i.severity == Severity.ERROR for i in issues)
