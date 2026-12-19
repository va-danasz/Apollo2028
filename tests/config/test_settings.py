"""Reading the config/ files: YAML parsing, error messages, and the real files in the repo."""

import pytest

from apollo_debrief import settings
from apollo_debrief.settings import (
    ConfigError,
    load_action_catalog,
    load_config,
    load_rules,
    load_schema_map,
    load_yaml,
)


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
        "fallback_export_path: x.json\n"
        "phases: {opening_until: 0.15, final_from: 0.8}\n"
        "gaps: {min_length_days: 21, top_n: 2}\n"
        "gap: {min_length_days: 21}\n",  # extra, misspelled key
        encoding="utf-8")
    with pytest.raises(ConfigError, match=r"config/config\.yaml is invalid"):
        load_config()


def test_missing_required_section(config_dir):
    (config_dir / "config.yaml").write_text(
        "fallback_export_path: x.json\nphases: {opening_until: 0.15, final_from: 0.8}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="gaps"):
        load_config()


def test_top_level_list_is_refused(config_dir):
    (config_dir / "actions.yaml").write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="is invalid"):
        load_action_catalog()


def test_valid_minimal_files(config_dir):
    (config_dir / "config.yaml").write_text(
        "fallback_export_path: data/x.json\n"
        "phases: {opening_until: 0.1, final_from: 0.9}\n"
        "gaps: {min_length_days: 1, top_n: 1}\n", encoding="utf-8")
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
