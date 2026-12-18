"""Exercise the VS Code settings comparison without an installed extension."""

import unittest

import copilot_check as gate


class SettingsTest(unittest.TestCase):
    def test_identity_disclosure_is_separate_and_nullable(self) -> None:
        rows, anchor = gate.documented_settings()
        self.assertIsNotNone(anchor)
        self.assertIn("captureIdentity", gate.configured_settings())
        self.assertEqual(rows["captureIdentity"], ("bool or null", "`null`"))
        self.assertEqual(rows["captureContent"], ("bool", "`false`"))

    def test_union_order_does_not_change_the_schema(self) -> None:
        for types in (["boolean", "null"], ["null", "boolean"]):
            self.assertEqual(self.compare_identity(types, None), [])

    def test_schema_and_default_drift_are_reported(self) -> None:
        self.assertTrue(self.compare_identity("boolean", None))
        self.assertTrue(self.compare_identity(["boolean", "string"], None))
        self.assertTrue(self.compare_identity(["boolean", "null"], False))

    def test_no_default_is_distinct_from_null(self) -> None:
        errors = gate.compare(
            {"captureIdentity": {"type": ["boolean", "null"]}},
            "fixture",
            {"captureIdentity": ("bool or null", "`null`")},
            "Fixture with one key",
            {"captureIdentity"},
        )
        self.assertEqual(len(errors), 1)

    @staticmethod
    def compare_identity(kind: str | list[str], default: bool | None) -> list[str]:
        return gate.compare(
            {"captureIdentity": {"type": kind, "default": default}},
            "fixture",
            {"captureIdentity": ("bool or null", "`null`")},
            "Fixture with one key",
            {"captureIdentity"},
        )


if __name__ == "__main__":
    _ = unittest.main()
