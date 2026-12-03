import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest

VERSIONS = Path(__file__).parents[2] / "migrations" / "versions"


@pytest.mark.parametrize("file,table", [("0002_human_checks.py", "human_checks"),
                                        ("0003_failure_labels.py", "failure_labels")])
def test_downgrade_refuses_to_drop_a_populated_label_table(file, table):
    spec = importlib.util.spec_from_file_location("mig", VERSIONS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.op = MagicMock()
    mod.downgrade()
    sql = "".join(c.args[0] for c in mod.op.execute.call_args_list)
    guard, drop = sql.find("RAISE EXCEPTION"), sql.find(f"DROP TABLE {table}")
    assert 0 <= guard < drop
    assert f"SELECT 1 FROM {table}" in sql[:drop]
