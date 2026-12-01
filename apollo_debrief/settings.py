from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]  # project root


def load_yaml(name: str) -> dict:
    """Read a YAML file from the config/ folder."""
    with open(ROOT / "config" / name, encoding="utf-8") as f:
        return yaml.safe_load(f)
