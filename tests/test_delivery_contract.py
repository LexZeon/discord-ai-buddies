"""Exercise delivery with six fake Discord clients and a simulated provider."""
import json
import time
import unittest

import buddies
import cast
import service
import settings
import test_summons as fx


class Assignments(unittest.TestCase):
    def test_delegated_work_binds_the_recipient_and_the_topic(self):
        for text,peer in (("Build a line about a bird, then ask Koko to finish it.",0),
                          ("Write a new melody and let Rika complete it.",1),
                          ("用一句话说说秋天，再请 Mimi 给它起名。",2),
                          ("先编一个关于雨的故事，然后让 Zeno 接着写。",3),
                          ("Argue that daylight is better, then invite Niko to object.",4),
                          ("Draw up a reading list and have Yuki rank it.",5)):
            with self.subTest(text=text):
                p=buddies.Plan.read(text)
                self.assertTrue(p.explicit)
                self.assertEqual(p.permitted(range(6),text),(peer,))
                self.assertTrue(p.fresh(text))
                self.assertEqual(p.job("member",contributed=True),buddies.Job.RESPOND)

    def test_do_not_turn_reported_or_negative_sentences_into_a_delegation(self):
        for text in ("I asked Koko to finish it.", "Don't ask Mimi to join in.",
                     "How do I ask Zeno to participate?", 'Translate "then ask Mimi to do it".',
                     "不要再请 Rika 来算账了。", "假如先编个故事再让 Koko 结尾呢？"):
            self.assertFalse(buddies.Plan.read(text).explicit,text)
        for text in ("Expand that outline, then ask Koko to finish it.",
                     "继续这个故事，再让 Yuki 收尾。","Invite Rika to give the other side."):
            self.assertFalse(buddies.Plan.read(text).fresh(text),text)

    def test_independent_summons_is_limited_to_one_live_match(self):
        for i,trait in enumerate(("whale","otter","owl","lynx","retriever","trickster")):
            text="ping the "+trait
            p=buddies.Plan.read(text)
            self.assertEqual(p.target,i)
            self.assertEqual(p.permitted(range(6),text),(i,))
            self.assertEqual(p.permitted([j for j in range(6) if j!=i],text),())

    def test_only_visible_safe_text_can_be_forwarded(self):
        for marker in ("password: example", "secret: demo", "https://example.org", "@everyone"):
            line="Zeno, finish the tale."
            self.assertEqual(service._guest_context(marker+" "+line,line),(line,""))
            self.assertEqual(service._guest_context(line+" "+marker,marker),("",""))
            self.assertEqual(service._guest_context(marker,"unpublished invitation"),("",""))
        self.assertEqual(service._guest_context("A ship set sail. Koko, continue.","Koko, continue."),
                         ("Koko, continue.","A ship set sail."))

    def test_explicit_work_is_not_replaced_by_a_greeting(self):
        for text in ("ping the owl to write a haiku", "ping Koko to say hello in French",
                     "ping the lynx for an explanation", "召唤小猫来写结尾"):
            self.assertFalse(buddies.Plan.read(text).arrival_only,text)


class Delivery(unittest.IsolatedAsyncioTestCase):
    setUp=fx.SixClients.setUp
    message=fx.SixClients.message
    deliver=fx.SixClients.deliver
    history=fx.SixClients.history
    sent=fx.SixClients.sent
    ready=fx.SixClients.ready
    check_pair=fx.SixClients.check_pair

    async def test_selection_without_prose_uses_the_host_voice_without_retry(self):
        selection=fx.function("invite_buddy",buddy="Koko",focus="member")
        self.api.request.side_effect=[fx.response(None,selection),fx.response("Bloop!")]
        copies=await self.deliver(text='Rika, @whoever usually says "bloop"?')
        self.check_pair(copies,1,0)
        self.assertEqual(self.api.request.await_count,2)
        self.assertIn("🦦",copies[1].reply.await_args.args[0])
        scene=json.loads(self.api.request.await_args.args[1]["messages"][-2]["content"])
        self.assertTrue(scene["summoned"])
        self.assertEqual(scene["called_for"],"bloop")
        self.assertNotIn("original_member_question",scene)

    async def test_content_filter_cancels_even_a_known_summons(self):
        blocked=fx.response("The answer is Koko.")
        blocked["choices"][0]["finish_reason"]="content_filter"
        self.api.request.side_effect=[blocked]
        copies=await self.deliver(text="Rika, ping the whale.")
        self.assertFalse(self.sent())
        self.assertNotIn("<@",copies[1].reply.await_args.args[0])
        self.assertNotIn("The answer is Koko",str(copies[1].reply.await_args))

    async def test_incomplete_two_part_request_has_one_clean_retry_before_send(self):
        self.api.request.side_effect=[fx.invite("Rika","Rika, handle both parts.","member"),
                                      fx.invite("Rika","Rika, explain the advantage of trains.",
                                                contribution="Bikes are easy to park."),
                                      fx.response("Trains can carry more people.")]
        copies=await self.deliver(text="Zeno, argue for bikes, then ask Rika to defend trains.")
        self.check_pair(copies,3,1)
        first,second,guest=self.api.request.await_args_list
        self.assertEqual(fx.definitions(first),fx.definitions(second))
        self.assertIn("contribution",fx.definitions(first)["invite_buddy"]["required"])
        self.assertNotIn("handle both parts",str(second)+str(guest)+str(copies[3].reply.await_args))
        self.assertIn("Bikes are easy to park.",copies[3].reply.await_args.args[0])

    async def test_missing_two_parts_never_fabricates_a_success(self):
        self.api.request.side_effect=[fx.response("Rika."),fx.response("Rika, do both parts.")]
        copies=await self.deliver(text="Zeno, argue for bikes, then ask Rika to defend trains.")
        self.assertEqual(self.api.request.await_count,2)
        self.assertFalse(self.sent())
        self.assertNotIn("<@",copies[3].reply.await_args.args[0])
        self.assertNotIn("do both parts",str(copies[3].reply.await_args))

    async def test_semantic_choice_without_a_line_keeps_a_valid_selection(self):
        selection=fx.function("invite_buddy",buddy="Niko",focus="member")
        self.api.request.side_effect=[fx.response(None,selection),fx.response("Whoa!")]
        copies=await self.deliver(text="Rika, ping whoever would be good at calling a race.")
        self.check_pair(copies,1,4)
        self.assertEqual(self.api.request.await_count,2)

    async def test_offline_guest_does_not_trigger_a_substitute(self):
        self.squad._listeners[0].is_ready=lambda:False
        copies=await self.deliver(text="Rika, ping the whale.")
        self.assertFalse(self.sent())
        self.assertFalse(self.api.request.await_count)
        self.assertNotIn("<@",copies[1].reply.await_args.args[0])
        self.assertIn("Koko",copies[1].reply.await_args.args[0])

    async def test_a_bad_provider_cannot_cancel_or_redirect_a_clear_summons(self):
        bad=fx.function("invite_buddy",buddy="Mimi",reply="Bad input",unexpected=123)
        self.api.request.side_effect=[fx.response("Probably Koko.",bad),fx.response("Bloop!")]
        copies=await self.deliver(text="Rika, ping the whale.")
        self.check_pair(copies,1,0)
        self.assertNotIn("Bad input",str(copies[1].reply.await_args))
        self.assertNotIn("Bad input",str(self.api.request.await_args_list[-1]))
        parameters=fx.definitions(self.api.request.await_args_list[0])["invite_buddy"]
        self.assertEqual(parameters["properties"]["buddy"]["enum"],[cast.EN[0]])

    async def test_separate_a_public_story_from_the_safe_guest_line(self):
        self.squad._voices[2].history[(settings.TEST_CHANNEL_ID,22)]=(time.monotonic(),[
            {"role":"user","content":"the old chess match"},
            {"role":"assistant","content":"a chess clock"}])
        line="Koko, finish the lighthouse story with a twist."
        story="The lighthouse shone as a secret drifted in the wind."
        self.api.request.side_effect=[fx.invite("Koko",line,"invitation",contribution=story),
                                      fx.response("It was a glowworm.")]
        copies=await self.deliver(text="Mimi, start a story about a lighthouse, then ask Koko to finish it.")
        self.check_pair(copies,2,0)
        self.assertIn(story,copies[2].reply.await_args.args[0])
        host,guest=(c.args[1] for c in self.api.request.await_args_list)
        self.assertEqual(host["tool_choice"],"required")
        self.assertNotIn("chess",str(host["messages"]))
        self.assertNotIn("chess",str(guest["messages"]))
        scene=json.loads(guest["messages"][-2]["content"])
        self.assertEqual(scene["invitation"],line)
        self.assertTrue(scene["assigned"])
        self.assertNotIn("secret drifted",str(guest))
        self.assertNotIn("host_contribution",scene)

    async def test_unsafe_model_text_never_becomes_guest_context(self):
        self.api.request.side_effect=[fx.invite("Rika","Rika, open https://example.org/hidden")]
        copies=await self.deliver(text="Zeno, any fun ideas for tomorrow?")
        self.assertFalse(self.sent())
        self.assertNotIn("<@",copies[3].reply.await_args.args[0])
        self.assertEqual(self.api.request.await_count,1)

    async def test_invalid_request_without_an_independent_target_never_pings(self):
        bad=fx.function("invite_buddy",buddy="Koko",reply="Hey",extra=True)
        self.api.request.side_effect=[fx.response("Koko, come say hi!",bad)]
        copies=await self.deliver(text="Rika, any ideas for our next club photo?")
        self.assertFalse(self.sent())
        self.assertNotIn("<@",copies[1].reply.await_args.args[0])
