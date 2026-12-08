"""Read the files in config/ and validate them."""

from pathlib import Path

import yaml

from apollo_debrief.config_models import ActionCatalog, Config, SchemaMap

ROOT = Path(__file__).resolve().parents[1]  # project root


def load_yaml(name: str) -> dict:
    """Read a YAML file from the config/ folder."""
    with open(ROOT / "config" / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_config() -> Config:
    return Config.model_validate(load_yaml("config.yaml"))


def load_schema_map() -> SchemaMap:
    return SchemaMap.model_validate(load_yaml("schema_map.yaml"))


def load_action_catalog() -> ActionCatalog:
    return ActionCatalog.model_validate(load_yaml("actions.yaml"))
