"""Use a separate PostgreSQL database for commerce integration tests."""
import os
from sqlalchemy.engine import make_url

url = os.getenv("TEST_DATABASE_URL")
if url:
    if make_url(url).database != "twiggy_test":
        raise RuntimeError("TEST_DATABASE_URL must point to a dedicated database named twiggy_test")
    os.environ["DATABASE_URL"] = url
    os.environ["SIMULATOR_ENABLED"] = "false"
    os.environ["GOOGLE_GEOCODING_ENABLED"] = "false"
    os.environ["GOOGLE_ROUTES_ENABLED"] = "false"
    os.environ["EVAL_TOKEN_ENABLED"] = "true"
