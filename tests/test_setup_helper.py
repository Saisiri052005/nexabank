import importlib.util
import unittest
from pathlib import Path


HELPER_PATH = Path(__file__).resolve().parents[1] / "database" / "setup_local.py"
SPEC = importlib.util.spec_from_file_location("setup_local", HELPER_PATH)
SETUP_HELPER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SETUP_HELPER)


class SetupHelperTests(unittest.TestCase):
    def test_schema_helper_runs_only_expected_create_and_use_statements(self):
        statements = SETUP_HELPER.get_schema_statements()
        self.assertEqual(len(statements), 5)
        self.assertTrue(statements[0].startswith("CREATE DATABASE IF NOT EXISTS nexabank"))
        self.assertEqual(statements[1].upper(), "USE NEXABANK")
        self.assertEqual(
            sum(statement.upper().startswith("CREATE TABLE IF NOT EXISTS") for statement in statements),
            3,
        )
        self.assertFalse(any("DROP " in statement.upper() for statement in statements))


if __name__ == "__main__":
    unittest.main()
