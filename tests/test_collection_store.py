from __future__ import annotations

import unittest
from dataclasses import replace

from core.collection_store import CollectionStore
from tests.helpers import make_character


class CollectionStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = CollectionStore(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def test_sync_inserts_updates_and_removes_records(self) -> None:
        alpha = make_character("alpha", name="Alpha")
        beta = make_character("beta", name="Beta")
        self.store.sync([alpha, beta])
        self.assertEqual(set(self.store.records()), {"alpha", "beta"})

        self.store.activate("alpha")
        self.store.sync([replace(alpha, name="Alpha Renamed"), make_character("gamma")])

        records = self.store.records()
        self.assertEqual(set(records), {"alpha", "gamma"})
        self.assertEqual(records["alpha"].name, "Alpha Renamed")
        self.assertTrue(records["alpha"].active)
        self.assertEqual(records["alpha"].launch_count, 1)
        self.assertFalse(records["gamma"].active)

    def test_activation_and_deactivation(self) -> None:
        self.store.sync([make_character("alpha")])

        self.assertTrue(self.store.activate("alpha"))
        self.assertTrue(self.store.is_active("alpha"))
        record = self.store.record("alpha")
        assert record is not None
        self.assertEqual(record.launch_count, 1)
        self.assertIsNotNone(record.last_used_at)

        self.assertTrue(self.store.activate("alpha"))
        record = self.store.record("alpha")
        assert record is not None
        self.assertEqual(record.launch_count, 2)

        self.store.deactivate("alpha")
        self.assertFalse(self.store.is_active("alpha"))
        self.assertEqual(self.store.active_ids(), ())

    def test_activate_unknown_character_returns_false(self) -> None:
        self.assertFalse(self.store.activate("missing"))
        self.assertFalse(self.store.is_active("missing"))

    def test_position_round_trip(self) -> None:
        self.store.sync([make_character("alpha")])
        self.assertIsNone(self.store.position("alpha"))

        self.store.set_position("alpha", 321, 654)

        self.assertEqual(self.store.position("alpha"), (321, 654))
        record = self.store.record("alpha")
        assert record is not None
        self.assertEqual(record.position, (321, 654))

    def test_initialization_metadata(self) -> None:
        self.assertFalse(self.store.is_initialized())
        self.store.mark_initialized()
        self.assertTrue(self.store.is_initialized())

    def test_sync_with_empty_collection_clears_records(self) -> None:
        self.store.sync([make_character("alpha")])
        self.store.sync([])
        self.assertEqual(self.store.records(), {})

    def test_recent_records_are_limited(self) -> None:
        self.store.sync([make_character("alpha"), make_character("beta")])
        self.store.activate("alpha")
        self.store.activate("beta")

        recent = self.store.recent_records(1)

        self.assertEqual(len(recent), 1)
        self.assertIn(recent[0].id, {"alpha", "beta"})


if __name__ == "__main__":
    unittest.main()
