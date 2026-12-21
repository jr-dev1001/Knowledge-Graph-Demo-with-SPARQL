import os
import sys
from pathlib import Path

# Never let tests use a real key from .env: an existing (empty) variable stops
# python-dotenv from loading it, so no test can call the OpenAI API by accident.
os.environ["OPENAI_API_KEY"] = ""
os.environ.pop("OPENAI_MODEL", None)

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))
APP = str(SRC / "app.py")
