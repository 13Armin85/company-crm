import unittest
from unittest.mock import MagicMock, patch

import sync


class WorkflowIdentityTests(unittest.TestCase):
    def tearDown(self):
        sync.SOURCE_IDENTITIES.clear()
        sync.SOURCE_OVERRIDES.clear()
        sync.TABLE_IDENTITIES.clear()
        sync.SOURCE_CONNECTION = None

    def test_differing_graph_is_kept_as_independent_pinned_snapshot(self):
        source, target = MagicMock(), MagicMock()
        source.cursor.return_value.__enter__.return_value.__iter__.return_value = iter(
            []
        )
        common = dict(
            definition_id="definition",
            number=1,
            status="published",
            settings_snapshot={},
            deleted_at=None,
        )
        original = {
            "source-version": dict(
                common, id="source-version", graph={"steps": ["source"]}
            )
        }
        test = {
            "test-version": dict(common, id="test-version", graph={"steps": ["test"]})
        }
        with patch.object(
            sync,
            "rows",
            side_effect=lambda connection, *_: (
                original if connection is source else test
            ),
        ):
            sync.prepare_native_identities(
                source, target, {"crm_workflow_versions": "id"}
            )
        clone = sync.SOURCE_IDENTITIES["source-version"]
        self.assertNotEqual(clone, "test-version")
        self.assertNotEqual(clone, "source-version")
        overrides = sync.SOURCE_OVERRIDES[("crm_workflow_versions", "source-version")]
        self.assertEqual(overrides["status"], "retired")
        self.assertGreaterEqual(overrides["number"], 1500000000)
        self.assertEqual(test["test-version"]["status"], "published")
        self.assertEqual(
            sync.translate({"version_id": "source-version"}), {"version_id": clone}
        )

    def test_same_graph_matches_existing_identity(self):
        source, target = MagicMock(), MagicMock()
        source.cursor.return_value.__enter__.return_value.__iter__.return_value = iter(
            []
        )
        common = dict(
            definition_id="definition",
            number=1,
            status="published",
            graph={},
            settings_snapshot={},
            deleted_at=None,
        )
        original = {"source-version": dict(common, id="source-version")}
        test = {"test-version": dict(common, id="test-version")}
        with patch.object(
            sync,
            "rows",
            side_effect=lambda connection, *_: (
                original if connection is source else test
            ),
        ):
            sync.prepare_native_identities(
                source, target, {"crm_workflow_versions": "id"}
            )
        self.assertEqual(sync.SOURCE_IDENTITIES["source-version"], "test-version")
        self.assertFalse(sync.SOURCE_OVERRIDES)

    def test_pinned_form_schema_is_not_replaced_by_test_schema(self):
        source, target = MagicMock(), MagicMock()
        source.cursor.return_value.__enter__.return_value.__iter__.return_value = iter(
            []
        )
        common = dict(layout_id="layout", number=1, deleted_at=None)
        original = {
            "source-form": dict(common, id="source-form", schema={"fields": ["source"]})
        }
        test = {"test-form": dict(common, id="test-form", schema={"fields": ["test"]})}
        with patch.object(
            sync,
            "rows",
            side_effect=lambda connection, *_: (
                original if connection is source else test
            ),
        ):
            sync.prepare_native_identities(source, target, {"crm_form_versions": "id"})
        self.assertNotEqual(sync.SOURCE_IDENTITIES["source-form"], "test-form")
        self.assertGreaterEqual(
            sync.SOURCE_OVERRIDES[("crm_form_versions", "source-form")]["number"],
            1500000000,
        )
        self.assertEqual(test["test-form"]["schema"], {"fields": ["test"]})


if __name__ == "__main__":
    unittest.main()
