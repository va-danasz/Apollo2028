"""Reading the config/ files: YAML parsing, error messages, and the real files in the repo."""

import pytest

from apollo_debrief import settings
from apollo_debrief.settings import (
    CONFIG_FILES,
    ConfigError,
    config_hash,
    files_hash,
    load_action_catalog,
    load_config,
    load_configs,
    load_rules,
    load_schema_map,
    load_yaml,
)
from apollo_debrief.validation.validate import check_text
from builders import make_config, make_rules, rule


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    """Point the loaders at an empty temporary config folder."""
    monkeypatch.setattr(settings, "CONFIG_DIR", tmp_path)
    return tmp_path


# --- the real files in config/ ------------------------------------------------

def test_real_config_files_are_valid():
    config = load_config()
    schema = load_schema_map()
    catalog = load_action_catalog()
    assert 0 < config.phases.opening_until < config.phases.final_from < 1
    assert schema.teams.fields.name, "the team name needs at least one path"
    assert schema.actions.fields.purchase_day, "purchase_day needs at least one path"
    assert catalog.categories


def test_real_rules_file_is_valid():
    rules = load_rules()
    assert rules.rules, "rules.yaml should have at least one rule"


def test_invalid_rules_file_names_the_problem(config_dir):
    (config_dir / "rules.yaml").write_text(
        "rules:\n  r:\n    kind: no_decisions\n    section: opening\n    importance: 3\n"
        "    template: '{team} on day {day}'\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"(?s)config/rules\.yaml is invalid.*\{day\}"):
        load_rules()


def test_real_catalog_has_dashboard_as_non_decision():
    catalog = load_action_catalog()
    assert catalog.counts_as_decision("dashboard") is False
    assert catalog.counts_as_decision("staffing") is True


def test_real_decisions_have_a_text_for_what_the_team_did():
    categories = load_action_catalog().categories.values()
    assert [a for c in categories if c.counts_as_decision for a, names in c.actions.items() if not names.done] == []


def test_real_texts_have_no_banned_phrases():
    config = load_config()
    texts = [config.report.title, config.report.empty_section, *config.report.questions.general]
    for r in load_rules().rules.values():
        texts += [t for t in (r.template, r.template_with_non_decisions, r.question) if t]
    texts += [names.done for c in load_action_catalog().categories.values() for names in c.actions.values() if names.done]
    for text in texts:
        found = [p for code, p in check_text(text, None, [], config.validation.banned_phrases)]
        assert found == [], text


# --- YAML parsing ---------------------------------------------------------------

def test_only_true_false_are_booleans(config_dir):
    (config_dir / "x.yaml").write_text(
        "a: yes\nb: no\nc: on\nd: off\ne: true\nf: FALSE\ng: True\nno: label\n", encoding="utf-8")
    assert load_yaml("x.yaml") == {
        "a": "yes", "b": "no", "c": "on", "d": "off", "e": True, "f": False, "g": True, "no": "label",
    }


def test_numbers_still_parsed(config_dir):
    (config_dir / "x.yaml").write_text("a: 21\nb: 0.15\nc: '21'\n", encoding="utf-8")
    assert load_yaml("x.yaml") == {"a": 21, "b": 0.15, "c": "21"}


def test_python_tags_are_refused(config_dir):
    """The loader is a SafeLoader: no arbitrary Python objects."""
    (config_dir / "x.yaml").write_text("a: !!python/object/apply:os.system ['echo hi']\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_yaml("x.yaml")


@pytest.mark.parametrize("text", [
    "a: 1\nb: 2\na: 3\n",
    "rules:\n  x: {k: 1}\n  y: {k: 1}\n  x: {k: 2}\n",
    "l:\n  - {a: 1, 'a': 2}\n",  # quoted or not: the same key
])
def test_duplicate_key_is_refused(config_dir, text):
    (config_dir / "x.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=r"(?s)config/x\.yaml is not valid YAML.*'[ax]' is there twice \(first on line \d"):
        load_yaml("x.yaml")


def test_list_as_a_key_is_refused(config_dir):
    (config_dir / "x.yaml").write_text("[a, b]: 1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_yaml("x.yaml")


def test_same_key_in_different_mappings_is_fine(config_dir):
    (config_dir / "x.yaml").write_text("a: {k: 1}\nb: {k: 2}\n1: one\n'1': text\n", encoding="utf-8")
    assert load_yaml("x.yaml") == {"a": {"k": 1}, "b": {"k": 2}, 1: "one", "1": "text"}


# --- error messages -------------------------------------------------------------

def test_missing_file(config_dir):
    with pytest.raises(ConfigError, match=r"config/config\.yaml not found"):
        load_config()


def test_directory_instead_of_file(config_dir):
    (config_dir / "config.yaml").mkdir()
    with pytest.raises(ConfigError, match="cannot be opened"):
        load_config()


def test_not_utf8(config_dir):
    (config_dir / "config.yaml").write_bytes(b"fallback_export_path: \xff\xfe\n")
    with pytest.raises(ConfigError, match="not UTF-8"):
        load_config()


def test_invalid_yaml(config_dir):
    (config_dir / "config.yaml").write_text("phases: [unclosed\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_config()


@pytest.mark.parametrize("text", ["", "   \n", "# only a comment\n"])
def test_empty_file(config_dir, text):
    (config_dir / "config.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="is empty"):
        load_config()


def test_misspelled_key_is_refused(config_dir):
    (config_dir / "config.yaml").write_text(
        "fallback_export_path: x.json\noutput_dir: out\n"
        "phases: {opening_until: 0.15, final_from: 0.8}\n"
        "gaps: {min_length_days: 21, top_n: 2}\n"
        "report: {title: T, max_facts_per_section: {opening: 1, middle: 1, final: 1, compare: 1}, empty_section: E, "
        "questions: {total: 1, from_facts: 0, general: [Q]}}\n"
        "llm: {send_by: line, temperature: 0, seed: 1, attempts: 1, max_tokens: 100, timeout_seconds: 5}\n"
        "validation: {banned_phrases: []}\n"
        "gap: {min_length_days: 21}\n",  # extra, misspelled key
        encoding="utf-8")
    with pytest.raises(ConfigError, match=r"(?s)config/config\.yaml is invalid.*\ngap\n"):
        load_config()


def test_missing_required_section(config_dir):
    (config_dir / "config.yaml").write_text(
        "fallback_export_path: x.json\noutput_dir: out\nphases: {opening_until: 0.15, final_from: 0.8}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="gaps"):
        load_config()


def test_top_level_list_is_refused(config_dir):
    (config_dir / "actions.yaml").write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="is invalid"):
        load_action_catalog()


def test_valid_minimal_files(config_dir):
    (config_dir / "config.yaml").write_text(
        "fallback_export_path: data/x.json\noutput_dir: out\n"
        "phases: {opening_until: 0.1, final_from: 0.9}\n"
        "gaps: {min_length_days: 1, top_n: 1}\n"
        "report: {title: T, max_facts_per_section: {opening: 1, middle: 1, final: 1, compare: 1}, empty_section: E, "
        "questions: {total: 1, from_facts: 0, general: [Q]}}\n"
        "llm: {send_by: line, temperature: 0, seed: 1, attempts: 1, max_tokens: 100, timeout_seconds: 5}\n"
        "validation: {banned_phrases: []}\n", encoding="utf-8")
    (config_dir / "schema_map.yaml").write_text(
        "session: {fields: {}}\n"
        "teams: {path: players, fields: {name: [n]}}\n"
        "actions: {path: acts, fields: {purchase_day: [d]}}\n", encoding="utf-8")
    (config_dir / "actions.yaml").write_text("categories: {}\n", encoding="utf-8")

    assert load_config().gaps.top_n == 1
    schema = load_schema_map()
    assert schema.session.path == ""
    assert schema.teams.fields.current_day == []
    assert schema.actions.fields.activation_day == []
    assert load_action_catalog().categories == {}


# --- hashes ------------------------------------------------------------------------

def test_config_files_lists_every_real_config_file():
    assert set(CONFIG_FILES) == {p.name for p in settings.CONFIG_DIR.glob("*.yaml")}


@pytest.mark.parametrize("edited", CONFIG_FILES)
def test_config_hash_changes_with_any_file(config_dir, edited):
    for name in CONFIG_FILES:
        (config_dir / name).write_text("a: 1\n", encoding="utf-8")
    before = config_hash()
    assert config_hash() == before
    (config_dir / edited).write_text("a: 2\n", encoding="utf-8")
    assert config_hash() != before


def test_files_hash_sees_where_a_file_ends(tmp_path):
    a, b, c, d = (tmp_path / n for n in "abcd")
    for path, text in ((a, "xy"), (b, "z"), (c, "x"), (d, "yz")):
        path.write_text(text, encoding="utf-8")
    assert files_hash(a, b) != files_hash(c, d)
    assert files_hash(a).startswith("sha256:")


# --- topics: rules.yaml and config.yaml together -----------------------------------------------------

@pytest.mark.parametrize("topic, limits, problem", [
    ("quiet", {"quiet": 1}, None),
    (None, {}, None),
    ("qiuet", {"quiet": 1}, "without a limit.*qiuet"),
    (None, {"quiet": 1}, "no rule.*quiet"),
])
def test_topics_and_limits_must_match(monkeypatch, topic, limits, problem):
    monkeypatch.setattr(settings, "load_config", lambda: make_config(max_per_topic=limits))
    monkeypatch.setattr(settings, "load_rules", lambda: make_rules(r=rule(topic=topic)))
    if problem is None:
        assert load_configs().config.report.max_per_topic == limits
    else:
        with pytest.raises(ConfigError, match=problem):
            load_configs()
