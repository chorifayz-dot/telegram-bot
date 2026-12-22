import asyncio
import os
import sqlite3
import tempfile
import unittest
from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import bot
import content_generation
import content_publisher
import crm_db


class ChannelGateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        bot._CHANNEL_MEMBER_CACHE.clear()
        bot._CHANNEL_MEMBER_TASKS.clear()
        bot._CHANNEL_MEMBER_GENERATIONS.clear()
        bot._UNSUBSCRIBED_ATTEMPTS.clear()
        bot._UNSUBSCRIBED_FLOW_LOCK = asyncio.Lock()
        bot._CHANNEL_MEMBER_TASKS_LOCK = asyncio.Lock()
        bot._CHANNEL_MEMBER_LOOKUP_LIMIT = asyncio.Semaphore(10)

    async def test_membership_lookup_is_shared_and_cached(self):
        class FakeBot:
            def __init__(self):
                self.calls = 0

            async def get_chat_member(self, chat_id, user_id):
                self.calls += 1
                await asyncio.sleep(0.01)
                return SimpleNamespace(status="member")

        fake = FakeBot()
        results = await asyncio.gather(
            bot.get_channel_subscription_status(fake, -100, 51),
            bot.get_channel_subscription_status(fake, -100, 51),
            bot.get_channel_subscription_status(fake, -100, 51),
        )
        self.assertEqual(results, [True, True, True])
        self.assertEqual(fake.calls, 1)

        self.assertTrue(await bot.get_channel_subscription_status(fake, -100, 51))
        self.assertEqual(fake.calls, 1)
        self.assertTrue(await bot.get_channel_subscription_status(fake, -100, 51, force_refresh=True))
        self.assertEqual(fake.calls, 2)

    async def test_unsubscribed_member_gets_two_reply_warnings_before_deletion(self):
        class FakeBot:
            def __init__(self):
                self.channel_lookups = 0
                self.channel_status = "left"
                self.restrict_chat_member = AsyncMock(side_effect=AssertionError("must not restrict without storage"))

            async def get_chat_member(self, chat_id, user_id):
                if chat_id == content_publisher.CHANNEL_ID:
                    self.channel_lookups += 1
                    return SimpleNamespace(status=self.channel_status)
                return SimpleNamespace(status="member")

        fake_bot = FakeBot()
        chat_id, user_id = -100123, 987

        def make_message():
            return SimpleNamespace(
                bot=fake_bot,
                chat=SimpleNamespace(id=chat_id, type="supergroup"),
                from_user=SimpleNamespace(id=user_id, is_bot=False),
                text="A test question",
                caption=None,
                delete=AsyncMock(),
                reply=AsyncMock(),
            )

        with (
            patch.object(bot, "CHANNEL_GATE_ENABLED", True),
            patch.dict(bot._STATE, {"content_store_ready": False}),
            patch.object(bot, "_UNSUBSCRIBED_ATTEMPTS", OrderedDict()),
        ):
            first = make_message()
            self.assertFalse(await bot.enforce_channel_subscription_on_message(first))
            first.delete.assert_not_awaited()
            first.reply.assert_awaited_once()
            self.assertIn("биринчи огоҳлантириш", first.reply.await_args.args[0])
            warning_markup = first.reply.await_args.kwargs["reply_markup"]
            self.assertEqual(warning_markup.inline_keyboard[0][0].url, "https://t.me/deport_zapreet_ochish")
            fake_bot.restrict_chat_member.assert_not_awaited()

            second = make_message()
            self.assertFalse(await bot.enforce_channel_subscription_on_message(second))
            second.delete.assert_not_awaited()
            second.reply.assert_awaited_once()
            self.assertIn("Иккинчи", second.reply.await_args.args[0])

            third = make_message()
            self.assertTrue(await bot.enforce_channel_subscription_on_message(third))
            third.delete.assert_awaited_once()
            third.reply.assert_not_awaited()

            fourth = make_message()
            self.assertTrue(await bot.enforce_channel_subscription_on_message(fourth))
            fourth.delete.assert_awaited_once()
            fourth.reply.assert_not_awaited()
            self.assertEqual(fake_bot.channel_lookups, 1)
            fake_bot.restrict_chat_member.assert_not_awaited()

            fake_bot.channel_status = "member"
            bot.invalidate_channel_status(chat_id, user_id)
            joined = make_message()
            self.assertFalse(await bot.enforce_channel_subscription_on_message(joined))
            joined.delete.assert_not_awaited()
            joined.reply.assert_not_awaited()
            self.assertNotIn((chat_id, user_id), bot._UNSUBSCRIBED_ATTEMPTS)

            fake_bot.channel_status = "left"
            bot.invalidate_channel_status(chat_id, user_id)
            left_again = make_message()
            self.assertFalse(await bot.enforce_channel_subscription_on_message(left_again))
            left_again.delete.assert_not_awaited()
            left_again.reply.assert_awaited_once()
            self.assertIn("биринчи огоҳлантириш", left_again.reply.await_args.args[0])

    def test_subscription_and_restore_permission_checks(self):
        self.assertEqual(content_publisher.CHANNEL_ID, "@deport_zapreet_ochish")
        self.assertEqual(content_publisher.CHANNEL_JOIN_URL, "https://t.me/deport_zapreet_ochish")
        self.assertTrue(bot.is_allowed_target("@deport_zapreet_ochish"))
        self.assertTrue(bot.is_allowed_target("https://t.me/deport_zapreet_ochish"))
        self.assertFalse(bot.is_allowed_target("@zapret_reestr_ochish"))
        self.assertTrue(bot.is_channel_subscriber(SimpleNamespace(status="member")))
        self.assertFalse(bot.is_channel_subscriber(SimpleNamespace(status="left")))
        self.assertTrue(
            bot.is_channel_subscriber(SimpleNamespace(status="restricted", is_member=True))
        )
        self.assertFalse(
            bot.is_channel_subscriber(SimpleNamespace(status="restricted", is_member=False))
        )

        gated_member = SimpleNamespace(
            status="restricted",
            is_member=True,
            can_send_messages=False,
            can_send_audios=False,
            can_send_documents=False,
            can_send_photos=False,
            can_send_videos=False,
            can_send_video_notes=False,
            can_send_voice_notes=False,
            can_send_polls=False,
            can_send_other_messages=False,
            can_add_web_page_previews=False,
        )
        self.assertTrue(bot._is_full_channel_gate_restriction(gated_member))
        gated_member.can_send_photos = True
        self.assertFalse(bot._is_full_channel_gate_restriction(gated_member))
        self.assertFalse("пуллик" in bot.START_TEXT.lower())


class ContentSafetyTests(unittest.TestCase):
    def test_gemini_text_request_uses_grounded_search_without_storage(self):
        async def run_case():
            citation_url = "https://government.ru/news/123"
            response = {
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    '{"publishable":true,"headline":"Расмий хабар",'
                                    '"body":"🔹 Расмий маълумотни текширинг.",'
                                    f'"source_url":"{citation_url}","source_title":"Хабар",'
                                    '"image_prompt":"Neutral image","skip_reason":""}'
                                ),
                                "annotations": [
                                    {"type": "url_citation", "url": citation_url, "title": "Official source"}
                                ],
                            }
                        ],
                    }
                ],
            }
            with patch.object(
                content_generation,
                "_gemini_interaction",
                new=AsyncMock(return_value=response),
            ) as request:
                draft, sources = await content_generation._gemini_json_request([])
            payload = request.await_args.args[0]
            self.assertEqual(payload["tools"], [{"type": "google_search"}])
            self.assertIs(payload["store"], False)
            self.assertEqual(draft["source_url"], citation_url)
            self.assertEqual(sources[0]["title"], "Official source")

        asyncio.run(run_case())

    def test_source_allowlist_and_response_citations(self):
        self.assertTrue(content_generation._is_allowed_source("https://government.ru/news/123"))
        self.assertTrue(content_generation._is_allowed_source("https://xn--b1aew.xn--p1ai/news"))
        self.assertFalse(content_generation._is_allowed_source("http://government.ru/news"))
        self.assertFalse(content_generation._is_allowed_source("https://government.ru.attacker.example/news"))
        self.assertFalse(content_generation._is_allowed_source("https://government.ru:444/news"))

        text, sources = content_generation._response_text_and_sources(
            {
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "text",
                                "text": '{"publishable": false}',
                                "annotations": [
                                    {
                                        "type": "url_citation",
                                        "url": "https://government.ru/news/123",
                                        "title": "Official notice",
                                    }
                                ],
                            }
                        ],
                    }
                ]
            }
        )
        self.assertEqual(content_generation._parse_json_object(text), {"publishable": False})
        self.assertEqual(sources[0]["title"], "Official notice")

    def test_pending_gate_state_persists_prior_permissions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "gate.sqlite3")
            with (
                patch.object(content_publisher, "CONTENT_DB_PATH", db_path),
                patch.object(content_publisher, "CONTENT_STORAGE_PERSISTENT", True),
            ):
                content_publisher.init_content_store()
                snapshot = {"can_send_messages": True, "can_send_photos": False}
                content_publisher.register_channel_gate(100, 200, snapshot, None)
                self.assertEqual(
                    content_publisher.get_channel_gate_restore_state(100, 200),
                    {"previous_permissions": snapshot, "previous_until_date": None},
                )
                content_publisher.supersede_channel_gate(100, 200)
                self.assertIsNone(content_publisher.get_channel_gate_restore_state(100, 200))

    def test_legacy_persistent_gate_restores_saved_permissions(self):
        async def run_case(db_path):
            class FakeBot:
                def __init__(self):
                    self.member = SimpleNamespace(
                        status="restricted",
                        is_member=True,
                        until_date=None,
                        **{name: False for name in bot._CHANNEL_GATE_PERMISSIONS},
                    )
                    self.actions = []

                async def restrict_chat_member(self, **kwargs):
                    self.actions.append(kwargs)

                async def get_chat_member(self, chat_id, user_id):
                    return self.member

                async def get_chat(self, chat_id):
                    return SimpleNamespace(
                        permissions=bot.ChatPermissions(can_send_messages=True, can_send_photos=True)
                    )

            fake_bot = FakeBot()
            with (
                patch.object(content_publisher, "CONTENT_DB_PATH", db_path),
                patch.object(content_publisher, "CONTENT_STORAGE_PERSISTENT", True),
            ):
                content_publisher.init_content_store()
                content_publisher.register_channel_gate(
                    -100,
                    73,
                    {"can_send_messages": True, "can_send_photos": True},
                    None,
                )
                self.assertTrue(await bot._restore_channel_gate(fake_bot, -100, 73))
                self.assertEqual(len(fake_bot.actions), 1)
                self.assertTrue(fake_bot.actions[0]["permissions"].can_send_messages)
                self.assertTrue(fake_bot.actions[0]["permissions"].can_send_photos)
                self.assertIsNone(content_publisher.get_channel_gate_restore_state(-100, 73))

        with tempfile.TemporaryDirectory() as temp_dir:
            asyncio.run(run_case(str(Path(temp_dir) / "gate.sqlite3")))

    def test_image_failure_still_delivers_text_preview(self):
        async def run_case():
            fake_bot = SimpleNamespace(send_message=AsyncMock())
            citation_url = "https://government.ru/news/123"
            draft = {
                "publishable": True,
                "headline": "Расмий маълумот",
                "body": "🔹 Миграция қоидаларини расмий манбадан текширинг.",
                "source_url": citation_url,
                "source_title": "Model title is ignored for a verified citation",
                "image_prompt": "A calm public information scene",
                "skip_reason": "",
            }
            sources = [{"url": citation_url, "title": "Расмий манба сарлавҳаси"}]
            with (
                patch.object(content_generation, "BOT_ADMIN_ID", 999),
                patch.object(content_generation, "claim_ai_generation", return_value=True),
                patch.object(content_generation, "recent_ai_titles", return_value=[]),
                patch.object(content_generation, "_gemini_json_request", new=AsyncMock(return_value=(draft, sources))),
                patch.object(content_generation, "_generate_image", new=AsyncMock(side_effect=RuntimeError("image unavailable"))) as image_call,
                patch.object(content_generation, "create_draft", return_value=17) as create_call,
                patch.object(content_generation, "finish_ai_generation") as finish_call,
                patch.object(content_generation, "_IMAGE_FAILED_DATE", ""),
            ):
                await content_generation._generate_slot(fake_bot, "2026-11-27-08:00")

            image_call.assert_awaited_once()
            create_call.assert_called_once()
            self.assertIsNone(create_call.call_args.args[1])
            self.assertEqual(fake_bot.send_message.await_count, 1)
            preview = fake_bot.send_message.await_args.kwargs["text"]
            self.assertIn("Расмий манба сарлавҳаси", preview)
            self.assertIn("матнли қоралама сақланди", preview)
            self.assertIn("Тасдиқламасангиз каналга чиқмайди", preview)
            self.assertEqual(finish_call.call_args.args[:2], ("2026-11-27-08:00", "previewed"))

        asyncio.run(run_case())


class CRMAndDailyLimitTests(unittest.TestCase):
    def test_crm_creation_deduplicates_and_appends_activity(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "crm.sqlite3")
            with patch.dict(os.environ, {"CRM_DB_PATH": db_path}):
                crm_db.init_crm_store()
                first = crm_db.upsert_client(
                    501,
                    "Ali",
                    "Valiyev",
                    "ali_test",
                    "Salom",
                    "private",
                )
                repeat = crm_db.upsert_client(
                    501,
                    "Ali",
                    "Valiyev",
                    "ali_test",
                    "Ikkinchi savol",
                    "group",
                )

                connection = sqlite3.connect(db_path)
                connection.row_factory = sqlite3.Row
                clients = connection.execute(
                    "SELECT * FROM crm_clients WHERE telegram_user_id = 501"
                ).fetchall()
                activity = connection.execute(
                    "SELECT message_text FROM crm_activity WHERE telegram_user_id = 501 "
                    "ORDER BY id"
                ).fetchall()
                connection.close()

                self.assertTrue(first)
                self.assertFalse(repeat)
                self.assertEqual(len(clients), 1)
                self.assertEqual(clients[0]["source"], "private")
                self.assertEqual(clients[0]["last_source"], "group")
                self.assertEqual(
                    [row["message_text"] for row in activity],
                    ["Salom", "Ikkinchi savol"],
                )

    def test_daily_limit_first_blocked_then_expiry_allows_again(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "crm.sqlite3")
            with patch.dict(os.environ, {"CRM_DB_PATH": db_path}):
                crm_db.init_crm_store()
                first = crm_db.claim_group_message(-1001, 601)
                repeat = crm_db.claim_group_message(-1001, 601)

                connection = sqlite3.connect(db_path)
                connection.execute(
                    "UPDATE crm_group_restrictions "
                    "SET restricted_until = '2000-01-01T00:00:00+00:00' "
                    "WHERE chat_id = -1001 AND user_id = 601"
                )
                connection.commit()
                connection.close()

                after_day = crm_db.claim_group_message(-1001, 601)
                self.assertTrue(first["allowed"])
                self.assertTrue(first["first"])
                self.assertTrue(repeat["blocked"])
                self.assertTrue(after_day["allowed"])
                self.assertFalse(after_day["first"])

    def test_crm_admin_authorization_is_separate_from_content_admin(self):
        self.assertEqual(
            bot.parse_crm_admin_ids("123, 456,abc,,789"),
            {123, 456, 789},
        )
        self.assertEqual(
            bot.parse_crm_admin_ids(""),
            set(),
        )

    def test_document_text_is_not_saved_as_document_content(self):
        message = SimpleNamespace(
            document=SimpleNamespace(file_id="file-secret"),
            text=None,
            caption=None,
            photo=None,
            video=None,
            voice=None,
            audio=None,
        )
        self.assertEqual(
            crm_db.safe_message_text(message),
            "Хужжат юборилди",
        )


class DailyLimitAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_first_message_replies_and_restricts_without_repeated_warning(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = str(Path(temp_dir) / "crm.sqlite3")
            fake_bot = SimpleNamespace(
                restrict_chat_member=AsyncMock(),
            )
            message = SimpleNamespace(
                bot=fake_bot,
                chat=SimpleNamespace(id=-100500, type="supergroup"),
                from_user=SimpleNamespace(
                    id=700,
                    is_bot=False,
                    first_name="Ali",
                    last_name=None,
                    username="ali",
                ),
                text="Birinchi savol",
                caption=None,
                photo=None,
                document=None,
                video=None,
                voice=None,
                audio=None,
                reply=AsyncMock(),
                delete=AsyncMock(),
            )
            with patch.dict(os.environ, {"CRM_DB_PATH": db_path}):
                crm_db.init_crm_store()
                first_handled = await bot.enforce_one_message_per_day(message)
                repeat_handled = await bot.enforce_one_message_per_day(message)

            self.assertFalse(first_handled)
            self.assertTrue(repeat_handled)
            fake_bot.restrict_chat_member.assert_awaited_once()
            message.reply.assert_awaited_once()
            message.delete.assert_awaited_once()
            self.assertIn("@Bobur_fayzullayev1", message.reply.await_args.args[0])


if __name__ == "__main__":
    unittest.main()
