import asyncio
import json
import unittest
from unittest.mock import patch, AsyncMock, MagicMock

import test_hub
from cloudbuster import services


class ServiceTest(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_hub.ServerTest.asyncSetUp
    cmd = test_hub.ServerTest.cmd
    demo = test_hub.ServerTest.demo

    async def test_backups(self):
        i = await self.demo()
        await self.cmd("rule.save", rule={"name": "Test", "when": [{"type": "cycle", "on": 2, "off": 3}], "do": {"type": "alarm"}})
        await self.cmd("backup")
        file = self.store.backups()[0]
        self.assertNotIn("abc123", (self.store.folder / file).read_text())
        await self.cmd("rename", id=i, name="Anders")
        await self.cmd("rule.delete", id=self.hub.c["rules"][0]["id"])
        await self.cmd("restore", file=file)
        self.assertEqual(self.hub.c["devices"][0]["name"], "Demo-Zelt")
        self.assertEqual(self.hub.c["rules"][0]["name"], "Test")
        await self.cmd("restore", 400, file="../config.json")
        await self.cmd("arm", on=True)
        await self.cmd("restore", 400, file=file)
        for n in range(12):
            await self.cmd("rename", id=i, name=str(n))
        self.assertEqual(len(self.store.backups()), 10)

    async def test_discord(self):
        hook = "https://discord.com/api/webhooks/" + "1"*18 + "/" + "x"*64
        await self.cmd("discord", 400, url=hook.replace("discord.com", "example.org"))
        with patch.object(services, "notify", new_callable=AsyncMock) as send:
            await self.cmd("discord", url=hook)
            self.assertNotIn(hook, json.dumps(self.hub.state()))
            self.hub.event("error", "private")
            self.hub.event("alarm", "test")
            await asyncio.sleep(.02)
            send.assert_awaited_once_with(hook, "test")
            await self.cmd("discord", remove=True)
            self.assertNotIn(hook, self.store.file.read_text())

    async def test_version(self):
        with patch.object(services, "ClientSession") as client:
            client.return_value.__aenter__.return_value = MagicMock()
            response = client.return_value.__aenter__.return_value.get.return_value.__aenter__.return_value
            response.status = 200
            response.text = AsyncMock(return_value='__version__ = "0.10.0"')
            self.assertTrue((await self.cmd("update"))["new"])
