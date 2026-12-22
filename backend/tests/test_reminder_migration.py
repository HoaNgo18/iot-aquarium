import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from app.database import Base
from app.models import Reminder


def test_repeat_day_column_goes_up_and_down_without_losing_rows():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/0015_reminder_repeat_day.py"
    spec = importlib.util.spec_from_file_location("repeat_day_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.down_revision == "0014_telegram_worse"
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE reminders (id INTEGER PRIMARY KEY, title VARCHAR(120))"))
        connection.execute(text("INSERT INTO reminders VALUES (1, 'Thay nước')"))
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade()
            columns = {column["name"]: column for column in inspect(connection).get_columns("reminders")}
            assert columns["repeat_day"]["nullable"]
            assert connection.scalar(text("SELECT repeat_day FROM reminders")) is None
            module.downgrade()
        assert "repeat_day" not in {column["name"] for column in inspect(connection).get_columns("reminders")}
        assert connection.scalar(text("SELECT title FROM reminders")) == "Thay nước"
    assert "repeat_day" in Base.metadata.tables[Reminder.__tablename__].columns
