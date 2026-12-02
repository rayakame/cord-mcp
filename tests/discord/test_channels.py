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

from unittest import mock

import msgspec
import pytest

from cord_mcp.discord import channels, files, permissions, snowflakes, urls, users
from cord_mcp.discord.internal import routes
from tests.discord import hikari_test_helpers


@pytest.fixture
def mock_app():
    return mock.Mock()


class TestPermissionOverwrite:
    def test_unset(self):
        overwrite = channels.PermissionOverwrite(
            type=channels.PermissionOverwriteType.MEMBER, id=snowflakes.Snowflake(1234321)
        )
        msgspec.structs.force_setattr(overwrite, "allow", permissions.Permissions.CREATE_INSTANT_INVITE)
        msgspec.structs.force_setattr(overwrite, "deny", permissions.Permissions.CHANGE_NICKNAME)
        assert overwrite.unset == permissions.Permissions(-67108866)


class TestPartialChannel:
    @pytest.fixture
    def model(self, mock_app):
        return hikari_test_helpers.mock_class_namespace(channels.PartialChannel, rename_impl_=False)(
            app=mock_app, id=snowflakes.Snowflake(1234567), name="foo", type=channels.ChannelType.GUILD_NEWS
        )

    def test_str_operator(self, model):
        assert str(model) == "foo"

    def test_str_operator_when_name_is_None(self, model):
        msgspec.structs.force_setattr(model, "name", None)
        assert str(model) == "Unnamed PartialChannel ID 1234567"

    def test_mention_property(self, model):
        assert model.mention == "<#1234567>"


class TestDMChannel:
    @pytest.fixture
    def model(self, mock_app):
        return channels.DMChannel(
            id=snowflakes.Snowflake(12345),
            name="steve",
            last_message_id=snowflakes.Snowflake(12345),
            recipient=mock.Mock(spec_set=users.UserImpl, __str__=mock.Mock(return_value="snoop#0420")),
        )

    def test_str_operator(self, model):
        assert str(model) == "DMChannel with: snoop#0420"

    def test_shard_id(self, model):
        assert model.shard_id == 0


class TestGroupDMChannel:
    @pytest.fixture
    def model(self, mock_app):
        return channels.GroupDMChannel(
            id=snowflakes.Snowflake(136134),
            name="super cool group dm",
            last_message_id=snowflakes.Snowflake(3232),
            owner_id=snowflakes.Snowflake(1066),
            icon_hash="1a2b3c",
            is_managed=False,
            nicknames={snowflakes.Snowflake(1): "person 1", snowflakes.Snowflake(2): "person 2"},
            recipients={
                snowflakes.Snowflake(1): mock.Mock(spec_set=users.User, __str__=mock.Mock(return_value="snoop#0420")),
                snowflakes.Snowflake(2): mock.Mock(spec_set=users.User, __str__=mock.Mock(return_value="yeet#1012")),
                snowflakes.Snowflake(3): mock.Mock(spec_set=users.User, __str__=mock.Mock(return_value="nice#6969")),
            },
            application_id=None,
        )

    def test_str_operator(self, model):
        assert str(model) == "super cool group dm"

    def test_str_operator_when_name_is_None(self, model):
        msgspec.structs.force_setattr(model, "name", None)
        assert str(model) == "GroupDMChannel with: snoop#0420, yeet#1012, nice#6969"

    def test_make_icon_url_format_set_to_deprecated_ext_argument_if_provided(self, model):
        with mock.patch.object(
            routes, "CDN_CHANNEL_ICON", new=mock.Mock(compile_to_file=mock.Mock(return_value="file"))
        ) as route:
            assert model.make_icon_url(file_format="JPEG") == "file"

        route.compile_to_file.assert_called_once_with(
            urls.CDN_URL, channel_id=136134, hash="1a2b3c", size=4096, file_format="JPEG", lossless=True
        )

    def test_make_icon_url(self, model):
        assert model.make_icon_url(file_format="JPEG", size=16) == files.URL(
            "https://cdn.discordapp.com/channel-icons/136134/1a2b3c.jpeg?size=16"
        )

    def test_make_icon_url_without_optional_params(self, model):
        assert model.make_icon_url() == files.URL(
            "https://cdn.discordapp.com/channel-icons/136134/1a2b3c.png?size=4096"
        )

    def test_make_icon_url_when_hash_is_None(self, model):
        msgspec.structs.force_setattr(model, "icon_hash", None)
        assert model.make_icon_url() is None


class TestForumTag:
    @pytest.mark.parametrize(
        ("emoji", "expected_unicode_emoji", "expected_emoji_id"),
        [(123, None, 123), ("emoji", "emoji", None), (None, None, None)],
    )
    def test_emoji_parameters(self, emoji, expected_emoji_id, expected_unicode_emoji):
        tag = channels.ForumTag(name="testing", emoji=emoji)

        assert tag.emoji_id == expected_emoji_id
        assert tag.unicode_emoji == expected_unicode_emoji
