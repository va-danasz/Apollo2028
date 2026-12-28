"""Read the files in config/ and the LLM settings (environment, .env) and validate them."""

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ValidationError

from apollo_debrief.config_models import ActionCatalog, Config, LlmSettings, SchemaMap
from apollo_debrief.rules.kinds import RulesConfig

ROOT = Path(__file__).resolve().parents[1]  # project root
CONFIG_DIR = ROOT / "config"
ENV_FILE = ROOT / ".env"  # optional, not in git; see .env.example
CONFIG_FILES = ("config.yaml", "schema_map.yaml", "actions.yaml", "rules.yaml")


class ConfigError(Exception):
    """A config file or the LLM settings are missing, unreadable or do not match their model."""


@dataclass(frozen=True)
class Configs:
    """The content of every file in config/."""
    config: Config
    schema_map: SchemaMap
    catalog: ActionCatalog
    rules: RulesConfig


class _Loader(yaml.SafeLoader):
    """SafeLoader where only true/false (any case) are booleans.

    Standard YAML 1.1 also reads yes/no/on/off/y/n as booleans, so a key or label such as
    `no` would silently become False. Here those stay strings.

    A key that is there twice in the same mapping (e.g. two rules with one id) is an error; standard
    PyYAML silently keeps only the last one.
    """

    def construct_mapping(self, node, deep=False):
        first_seen = {}
        for key_node, _ in node.value:
            key = (key_node.tag, key_node.value) if isinstance(key_node, yaml.ScalarNode) else None
            if key in first_seen:
                raise yaml.constructor.ConstructorError(
                    "while reading a mapping", node.start_mark,
                    f"the key '{key_node.value}' is there twice (first on line {first_seen[key].line + 1})",
                    key_node.start_mark)
            if key is not None:
                first_seen[key] = key_node.start_mark
        return super().construct_mapping(node, deep)


_Loader.yaml_implicit_resolvers = {
    first: [(tag, regexp) for tag, regexp in resolvers if tag != "tag:yaml.org,2002:bool"]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"),
)


def load_yaml(name: str):
    """Read a YAML file from the config/ folder. Raises ConfigError if that is not possible."""
    path = CONFIG_DIR / name
    try:
        with open(path, encoding="utf-8") as f:
            return yaml.load(f, Loader=_Loader)  # noqa: S506 (_Loader is a SafeLoader)
    except FileNotFoundError:
        raise ConfigError(f"config/{name} not found") from None
    except OSError as e:
        raise ConfigError(f"config/{name} cannot be opened ({e.strerror})") from e
    except UnicodeDecodeError:
        raise ConfigError(f"config/{name} is not UTF-8 text") from None
    except yaml.YAMLError as e:
        raise ConfigError(f"config/{name} is not valid YAML:\n{e}") from e


def _validated[M: BaseModel](model: type[M], name: str) -> M:
    data = load_yaml(name)
    if data is None:
        raise ConfigError(f"config/{name} is empty")
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise ConfigError(f"config/{name} is invalid:\n{e}") from e


def load_config() -> Config:
    return _validated(Config, "config.yaml")


def load_schema_map() -> SchemaMap:
    return _validated(SchemaMap, "schema_map.yaml")


def load_action_catalog() -> ActionCatalog:
    return _validated(ActionCatalog, "actions.yaml")


def load_rules() -> RulesConfig:
    return _validated(RulesConfig, "rules.yaml")


def load_configs() -> Configs:
    """Every file in config/. Raises ConfigError for the first one that cannot be used."""
    configs = Configs(config=load_config(), schema_map=load_schema_map(), catalog=load_action_catalog(),
                      rules=load_rules())
    _check_topics(configs)
    return configs


def _check_topics(configs: Configs) -> None:
    """The topics in rules.yaml and their limits in config.yaml must match, so that a typo cannot switch a limit off."""
    used = {rule.topic for rule in configs.rules.rules.values() if rule.topic is not None}
    limited = set(configs.config.report.max_per_topic)
    if missing := sorted(used - limited):
        raise ConfigError(f"config/rules.yaml uses a topic without a limit in config/config.yaml "
                          f"(report.max_per_topic): {', '.join(missing)}")
    if unused := sorted(limited - used):
        raise ConfigError(f"config/config.yaml has a limit (report.max_per_topic) for a topic that no rule in "
                          f"config/rules.yaml has: {', '.join(unused)}")


def load_llm_settings() -> LlmSettings | None:
    """The LLM_* settings from the environment and .env; the environment wins. None if none of them is set.

    An empty value counts as not set, so an empty variable in the environment switches off the one in .env.
    """
    try:
        # interpolate=False: a "$" in a key stays as it is
        values = {**dotenv_values(ENV_FILE, interpolate=False, encoding="utf-8"), **os.environ}
    except OSError as e:
        raise ConfigError(f"{ENV_FILE.name} cannot be opened ({e.strerror})") from e
    except UnicodeDecodeError:
        raise ConfigError(f"{ENV_FILE.name} is not UTF-8 text") from None
    names = [field.alias for field in LlmSettings.model_fields.values()]
    found = {name: values[name].strip() for name in names if (values.get(name) or "").strip()}
    if not found:
        return None
    try:
        return LlmSettings.model_validate(found)
    except ValidationError as e:
        raise ConfigError(f"the LLM settings (environment variables or {ENV_FILE.name}) are invalid:\n{e}") from e


def files_hash(*paths: Path) -> str:
    """One fingerprint for the content of the files, in the given order: 'sha256:...'."""
    total = hashlib.sha256()
    for path in paths:
        total.update(hashlib.sha256(path.read_bytes()).digest())
    return f"sha256:{total.hexdigest()}"


def config_hash() -> str:
    """Fingerprint of every config file; changes when any of them is edited."""
    return files_hash(*(CONFIG_DIR / name for name in CONFIG_FILES))
