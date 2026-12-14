"""Exercise list edits without an AniList connection or real credentials."""

import unittest
from unittest.mock import AsyncMock, patch

import anilist as app


class ListEdits(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.entry = {"id": 123, "mediaId": 20, "status": "COMPLETED", "progress": 220}
        self.media = {
            "type": "ANIME",
            "episodes": 220,
            "chapters": None,
            "volumes": None,
            "mediaListEntry": self.entry,
        }
        self.viewer = {"name": "Test"}
        self.api = AsyncMock(side_effect=self.respond)
        self.enterContext(
            patch.multiple(app, WRITABLE=True, USERNAME="test", query=self.api)
        )

    def respond(self, doc, **variables):
        if "SaveMediaListEntry" in doc:
            return {"SaveMediaListEntry": self.entry}
        if "DeleteMediaListEntry" in doc:
            return {"DeleteMediaListEntry": {"deleted": True}}
        return {"Viewer": self.viewer, "Media": self.media}

    async def test_add_preserves_existing(self):
        self.assertFalse((await app.add_to_watchlist(20))["added"])
        self.assertEqual(self.api.await_count, 1)
        self.assertNotIn("mutation", self.api.await_args.args[0])

    async def test_add_new(self):
        self.media["mediaListEntry"] = None
        self.assertTrue((await app.add_to_watchlist(20))["added"])
        self.assertEqual(self.api.await_args.kwargs, {"mediaId": 20})
        self.assertIn("status:PLANNING", self.api.await_args.args[0])

    async def test_partial_edit(self):
        await app.update_list_entry(20, progress=0)
        self.assertEqual(self.api.await_args.kwargs, {"id": 123, "progress": 0})
        self.assertNotIn("$status", self.api.await_args.args[0])
        await app.update_list_entry(20, status="CURRENT", progress=12, score_100=80)
        self.assertEqual(
            self.api.await_args.kwargs,
            {"id": 123, "status": "CURRENT", "progress": 12, "scoreRaw": 80},
        )
        self.media.update(type="MANGA", chapters=40, volumes=5)
        await app.update_list_entry(20, volumes=3, score_100=0)
        self.assertEqual(
            self.api.await_args.kwargs, {"id": 123, "progressVolumes": 3, "scoreRaw": 0}
        )

    async def test_invalid_updates(self):
        for fields in ({}, {"volumes": 2}, {"progress": 221}):
            with self.assertRaises(ValueError):
                await app.update_list_entry(20, **fields)
        self.media["mediaListEntry"] = None
        with self.assertRaises(ValueError):
            await app.update_list_entry(20, status="PAUSED")
        self.assertFalse(any("mutation" in c.args[0] for c in self.api.await_args_list))

    async def test_account_and_read_only_guards(self):
        self.viewer["name"] = "Other"
        with self.assertRaises(ValueError):
            await app.update_list_entry(20, progress=42)
        with patch.object(app, "WRITABLE", False), self.assertRaises(ValueError):
            await app.remove_list_entry(20, 123, True)
        self.assertEqual(self.api.await_count, 1)
        self.assertNotIn("mutation", self.api.await_args.args[0])

    async def test_remove_requires_confirmation_and_matching_entry(self):
        with self.assertRaises(ValueError):
            await app.remove_list_entry(20, 123, False)
        self.api.assert_not_awaited()
        with self.assertRaises(ValueError):
            await app.remove_list_entry(20, 999, True)
        self.assertEqual(self.api.await_count, 1)
        self.assertTrue((await app.remove_list_entry(20, 123, True))["deleted"])
        self.assertIn("DeleteMediaListEntry", self.api.await_args.args[0])
        self.assertEqual(self.api.await_args.kwargs, {"id": 123})


if __name__ == "__main__":
    unittest.main()
