"""Explicit name lists have a format. The next invitation is a separate turn."""
import unittest
from unittest.mock import AsyncMock

import brain
import buddies
import cast
import settings
import test_summons as fx


class NameFormat(unittest.IsolatedAsyncioTestCase):
    def test_requests_in_both_languages(self):
        for question in ("Just list names for now.", "Names only, please.", "Just give me the name.",
                         "Only their names", "Just list the three names.", "只列出名字", "只回答名字。",
                         "Only give their names.", "Their names only.", "只给名字。", "只列出三个名字。", "仅列名字。",
                         "只说他们的名字", "只要名字就好"):
            self.assertTrue(buddies.names_only(question),question)
            self.assertTrue(buddies.declines(question),question)
        for question in ("Don't just list names. Explain.", "Not just the name.",
                         "I know only their names.", "What's your name?", "只说名字和理由。", "不只要名字。",
                         'Translate "names only".', "Just list names and explain your picks.",
                         "My only name is Jay.", "Don't just give me the name and leave."):
            self.assertFalse(buddies.names_only(question),question)

    def test_format_a_roster_without_guessing_from_prose_or_other_names(self):
        for raw,expected in [
                ("**Rika** 🦦, Zeno ❄️, and Yuki 🐈‍⬛","Rika, Zeno, Yuki"),
                ("🍀 mimi、Niko 和 Koko。","Mimi, Niko, Koko"),
                ("- Yuki\n- Rika\n- Zeno <:ice:12345>","Yuki, Rika, Zeno"),
                ("Zeno❄️Mimi🦉Rika🦦!","Zeno, Mimi, Rika"),
                ("Koko, Yuki, Niko 🐳","Koko, Yuki, Niko"),
                ("Koko, Yuki, Niko <a:spin:92345>","Koko, Yuki, Niko"),
                ("Mimi or Rika?","Mimi or Rika?"),
                ("Mimi, not Rika.","Mimi, not Rika."),
                ("Ada, Zeno, Lin","Ada, Zeno, Lin"),("C++, C#, GPT-4.1","C++, C#, GPT-4.1"),
                ("I don't know.","I don't know."),("🐳","🐳")]:
            self.assertEqual(buddies.format_names(raw),expected)

    def test_ambiguous_or_excluded_names_do_not_become_an_invitation_pool(self):
        for answer in ("Mimi or Rika?", "Zeno, not Mimi.", "Niko，不是 Zeno。", "Not Yuki."):
            visible=buddies.format_names(answer)
            self.assertEqual(visible,answer)
            self.assertTrue(buddies.Plan.read("@ them out",visible,host=0).ambiguous)

    async def test_every_voice_respects_the_format_for_one_turn_only(self):
        for voice in range(len(cast.EN)):
            model=AsyncMock(side_effect=["@Mimi. 🦉","Mimi. 🦉"])
            convo=brain.Conversation(model,voice=voice)
            key=(11,22)
            self.assertEqual(await convo.chat(key,"Who is the shy owl? Just give me the name."),"Mimi")
            prompt=model.await_args.args[0][0]["content"]
            self.assertNotIn("naturally use 1 to 3 emoji",prompt)
            self.assertEqual(convo.history[key][1][-1]["content"],"Mimi")
            convo.last.clear()
            self.assertEqual(await convo.chat(key,"Who is that again?"),"Mimi. 🦉")
            self.assertIn("naturally use 1 to 3 emoji",model.await_args.args[0][0]["content"])


class ListThenInvite(unittest.IsolatedAsyncioTestCase):
    setUp=fx.SixClients.setUp
    message=fx.SixClients.message
    deliver=fx.SixClients.deliver
    history=fx.SixClients.history
    sent=fx.SixClients.sent
    ready=fx.SixClients.ready
    check_pair=fx.SixClients.check_pair

    async def test_one_live_invitation_from_the_visible_names(self):
        self.api.request.side_effect=[fx.response("Niko, Mimi, Zeno 🦉"),
                                      fx.invite("Mimi","Mimi, come say hi!","member"),
                                      fx.response("wu… hi! 🦉")]
        copies=await self.deliver(text="Rika, pick three teammates. Just list names for now.")
        names="Niko, Mimi, Zeno"
        self.assertEqual(copies[1].reply.await_args.args[0],names)
        self.assertEqual(self.squad._voices[1].history[(settings.TEST_CHANNEL_ID,22)][1][-1]["content"],names)
        self.assertNotIn("invite_buddy",fx.definitions(self.api.request.await_args))
        self.assertFalse(self.sent())
        self.ready()
        copies=await self.deliver(mid=105,text="@ them out")
        self.assertIn("🦉",self.check_pair(copies,1,2))
        tool=fx.definitions(self.api.request.await_args_list[1])["invite_buddy"]
        self.assertCountEqual(tool["properties"]["buddy"]["enum"],names.split(", "))
