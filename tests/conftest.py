import os
import sys

os.environ.setdefault("JWT_SECRET_KEY", "test-secret")
os.environ.setdefault("DB_SERVICE_URL", "http://db.invalid")
os.environ.setdefault("DB_SERVICE_TOKEN", "test-token")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
