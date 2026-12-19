"""匯出 JSON Schema 到本資料夾：python shared/schemas/export.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from shared.schemas.models import ARTIFACT_MODELS, SCHEMA_VERSION, Checkpoint, TrialNotes  # noqa: E402

OUT = Path(__file__).parent


def main() -> None:
    items = {**ARTIFACT_MODELS, "checkpoint": Checkpoint, "trial_notes": TrialNotes}
    for name, model in items.items():
        schema = model.model_json_schema()
        schema["x-schema-version"] = SCHEMA_VERSION
        (OUT / f"{name}.schema.json").write_text(
            json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"exported {len(items)} schemas (v{SCHEMA_VERSION}) -> {OUT}")


if __name__ == "__main__":
    main()
