import json
import sys


def main() -> None:
    """`model-training` serves the UI on 127.0.0.1:8000; `model-training openapi` prints the schema."""
    if sys.argv[1:] == ["openapi"]:
        from .server import app

        print(json.dumps(app.openapi(), indent=2))
        return

    import uvicorn

    uvicorn.run("model_training.server:app", host="127.0.0.1", port=8000)
