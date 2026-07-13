import os


os.environ["APP_ENV"] = "test"
os.environ["SECRET_KEY"] = "test-only-secret-key-with-at-least-32-bytes"
os.environ["DATABASE_PATH"] = ":memory:"
