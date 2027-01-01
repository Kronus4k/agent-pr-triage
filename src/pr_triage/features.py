"""The feature list. It comes from the dbt file, where each feature has a reason why it is known at opening."""
import yaml

from pr_triage.settings import ROOT

CATEGORIES = ["agent", "repo_language"]


def feature_reasons() -> dict[str, str]:
    text = (ROOT / "dbt" / "models" / "features" / "pr_features.yml").read_text()
    model = next(m for m in yaml.safe_load(text)["models"] if m["name"] == "pr_features")
    return {c["name"]: c["config"]["meta"]["known_at_opening"] for c in model["columns"] if "config" in c}


FEATURES = list(feature_reasons())
