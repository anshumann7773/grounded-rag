"""Shared by the measurements: the questions, and one file for all results."""

import json
import re
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "web" / "results.json"
QUESTIONS = json.loads((ROOT / "eval" / "questions.json").read_text())


def plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def load(section: str, default):
    return json.loads(RESULTS.read_text()).get(section, default) if RESULTS.exists() else default


def save(section: str, data) -> None:
    results = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
    results[section] = data
    RESULTS.write_text(json.dumps(results, indent=1) + "\n")


def share(values) -> dict:
    """A share with its 95% interval, from resampling the questions 10,000 times."""
    values = np.asarray(values, dtype=float)
    picks = np.random.default_rng(0).integers(0, len(values), (10_000, len(values)))
    low, high = np.percentile(values[picks].mean(axis=1), [2.5, 97.5])
    return {"value": round(values.mean(), 4), "low": round(low, 4), "high": round(high, 4), "n": len(values)}
