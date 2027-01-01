"""The feature list. It comes from the dbt file, where each feature has a reason why it is known at opening."""
import yaml

from pr_triage.settings import ROOT

CATEGORIES = ["agent", "repo_language"]
TEXT_CATEGORIES = ["title_kind"]


def feature_reasons(name: str = "pr_features") -> dict[str, str]:
    text = (ROOT / "dbt" / "models" / "features" / "pr_features.yml").read_text()
    model = next(m for m in yaml.safe_load(text)["models"] if m["name"] == name)
    return {c["name"]: c["config"]["meta"]["known_at_opening"] for c in model["columns"] if "config" in c}


FEATURES = list(feature_reasons())
TEXT_FEATURES = list(feature_reasons("pr_text_features"))
