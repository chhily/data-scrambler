import datetime as dt
import unittest
from decimal import Decimal

import rules
import scramble_db


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.s = rules.Scrambler()

    def test_detect(self):
        self.assertEqual(rules.detect("EmailAddress", "nvarchar", []), "email")
        self.assertEqual(rules.detect("phone_number", "varchar", []), "phone")
        self.assertEqual(rules.detect("FullName", "nvarchar", []), "name")
        self.assertEqual(rules.detect("Salary", "decimal", []), "money")
        self.assertEqual(rules.detect("Photo", "varbinary", []), "other")

    def test_keys_are_kept(self):
        self.assertEqual(rules.suggest("id", "varchar", True), "keep")

    def test_same_input_same_output(self):
        a = self.s.value("Dara@x.test", "email", "fake", "nvarchar", 100)
        self.assertEqual(a, self.s.value("dara@x.test ", "email", "fake", "nvarchar", 100))
        self.assertTrue(a.endswith("@example.com"))

    def test_same_across_column_lengths(self):
        a = self.s.value("a@x.test", "email", "fake", "nvarchar", 100)
        self.assertEqual(a, self.s.value("a@x.test", "email", "fake", "nvarchar", 200))

    def test_ids_stay_unique_and_fit(self):
        out = [self.s.value(f"E{i:03}", "id", "fake", "varchar", 4) for i in range(500)]
        self.assertEqual(len(set(x.casefold() for x in out)), 500)
        self.assertTrue(all(len(x) == 4 for x in out))

    def test_types_are_preserved(self):
        self.assertIsInstance(self.s.value(dt.date(2000, 1, 1), "date", "jitter", "date"), dt.date)
        self.assertEqual(self.s.value(Decimal("850.00"), "money", "jitter", "decimal").as_tuple().exponent, -2)
        self.assertLessEqual(self.s.value(250, "number", "jitter", "tinyint"), 255)

    def test_null_and_redact(self):
        self.assertIsNone(self.s.value(None, "name", "fake", "nvarchar"))
        self.assertEqual(self.s.value("secret", "text", "redact", "varchar", 4), "[red")

    def test_linked_columns_must_match(self):
        cols = [{"schema": "dbo", "table": t, "column": "c", "kind": "id", "method": m}
                for t, m in (("a", "fake"), ("b", "keep"))]
        with self.assertRaises(SystemExit):
            scramble_db.check_links(cols, [("dbo", "a", "c", "dbo", "b", "c")])

    def test_quoting(self):
        self.assertEqual(scramble_db.q("a]b"), "[a]]b]")


if __name__ == "__main__":
    unittest.main()
