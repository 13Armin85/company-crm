import unittest
from merge import merge_row


class MergeTests(unittest.TestCase):
    def test_independent_edits_survive(self):
        self.assertEqual(
            merge_row({"a": 1, "b": 1}, {"a": 2, "b": 1}, {"a": 1, "b": 3}),
            ({"a": 2, "b": 3}, []),
        )

    def test_conflict_retains_test_value(self):
        self.assertEqual(merge_row({"a": 1}, {"a": 2}, {"a": 3}), ({"a": 3}, ["a"]))

    def test_initial_difference_is_preserved(self):
        self.assertEqual(merge_row(None, {"a": 2}, {"a": 3}), ({"a": 3}, ["a"]))

    def test_source_insertion(self):
        self.assertEqual(merge_row(None, {"a": 2}, None), ({"a": 2}, []))

    def test_repeated_application(self):
        self.assertEqual(merge_row({"a": 1}, {"a": 2}, {"a": 2}), ({"a": 2}, []))

    def test_independent_dynamic_fields(self):
        self.assertEqual(
            merge_row(
                {"data": {"a": 1, "b": 1}},
                {"data": {"a": 2, "b": 1}},
                {"data": {"a": 1, "b": 3}},
            ),
            ({"data": {"a": 2, "b": 3}}, []),
        )

    def test_deleted_json_key(self):
        self.assertEqual(
            merge_row({"a": 1, "b": 1}, {"b": 1}, {"a": 1, "b": 2}), ({"b": 2}, [])
        )


if __name__ == "__main__":
    unittest.main()
