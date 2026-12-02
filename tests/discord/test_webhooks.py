# Copyright (c) 2020 Nekokatt
# Copyright (c) 2021-present davfsa
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
from __future__ import annotations

import msgspec
import pytest

from cord_mcp.discord import webhooks


class TestPartialWebhook:
    @pytest.fixture
    def webhook(self):
        return webhooks.PartialWebhook(
            id=987654321,
            name="not a webhook",
            avatar_hash="hook",
            application_id=None,
        )

    def test_str(self, webhook):
        assert str(webhook) == "not a webhook"

    def test_str_when_name_is_None(self, webhook):
        msgspec.structs.force_setattr(webhook, "name", None)
        assert str(webhook) == "Unnamed webhook ID 987654321"

    def test_mention_property(self, webhook):
        assert webhook.mention == "<@987654321>"

    def test_default_avatar_url(self, webhook):
        assert webhook.default_avatar_url.url == "https://cdn.discordapp.com/embed/avatars/0.png"

    def test_make_avatar_url(self, webhook):
        result = webhook.make_avatar_url(file_format="JPEG", size=2048)

        assert result.url == "https://cdn.discordapp.com/avatars/987654321/hook.jpeg?size=2048"

    def test_make_avatar_url_when_no_avatar(self, webhook):
        msgspec.structs.force_setattr(webhook, "avatar_hash", None)

        assert webhook.make_avatar_url() is None


class TestIncomingWebhook:
    @pytest.fixture
    def webhook(self):
        return webhooks.IncomingWebhook(
            id=987654321,
            guild_id=123,
            channel_id=456,
            author=None,
            name="not a webhook",
            avatar_hash=None,
            token="abc123bca",
            application_id=None,
        )

    def test_webhook_id_property(self, webhook):
        assert webhook.webhook_id is webhook.id
