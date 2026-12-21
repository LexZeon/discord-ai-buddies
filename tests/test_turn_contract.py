"""A name, a guest invitation and a personal fact have different scopes."""
import json
import time
import unittest

import acting
import buddies
import chat_tools
import name_call
import profiles
import settings
import test_chat_tools as memories
import test_summons as fx


class Calls(unittest.TestCase):
    def test_command_boundary_is_independent_of_the_description(self):
        for verb in ("@ who","@who","@whoever","＠who","@ whoever","@ the one who"):
            raw=f"Rika, {verb} is most likly to say bloop!~"
            self.assertTrue(name_call.safe(raw),raw)
            normalized=buddies.normalize_ping(raw)
            self.assertTrue(normalized.startswith("Rika, ping "),normalized)
            self.assertEqual(buddies.normalize_ping(normalized),normalized)
            p=buddies.Plan.read(normalized.split(", ",1)[1])
            self.assertEqual(p.target,0)
            self.assertEqual(p.intent,buddies.Intent.INVITE)
        self.assertEqual(buddies.requested("@谁最喜欢解说"),4)
        self.assertTrue(name_call.safe("Rika，@ 谁爱吐泡泡"))
        semantic=buddies.Plan.read("@who would keep the score for a backyard derby")
        self.assertTrue(semantic.explicit)
        self.assertIsNone(semantic.target)
        self.assertEqual(semantic.permitted((1,3,4),"ping who could keep score"),(1,3,4))

    def test_handles_group_pings_quotes_and_contacts_never_become_a_search(self):
        for example in ("@other_person","@whoever","@everyone","@ here","<@22>","<@&42>",
                        "help@sample.example","@ unknown.example","don't @ the owl","@谁 @Rika",
                        "I said @ who is quiet",'"@ who is quiet"',"@ who is quiet\nand more"):
            text="Koko, "+example
            self.assertEqual(buddies.normalize_ping(text),text)
        for unsafe in ("Koko @somebody9","Koko @everyone","Koko someone@example.org",
                       "Koko, <@&23>","Koko @whoever.example"):
            self.assertFalse(name_call.safe(unsafe),unsafe)

    def test_a_quoted_trait_and_a_quoted_instruction_have_distinct_boundaries(self):
        for text in ('@ who always says "bloop"?',"@who would say ‘bloop’",
                     "@whoever says 'bloop'",'@谁会说「噗咕」','@说“噗咕”的那位',
                     "@who's the one who'd say bloop?"):
            self.assertTrue(name_call.safe("Rika, "+text),text)
            self.assertEqual(buddies.requested(text),0,text)
        for text in ('"@who says bloop?"','@ "who says bloop"','@who says “bloop',
                     '“@ 谁会说噗咕”','@who says "<@42>"','@who says "@everyone"'):
            self.assertEqual(buddies.normalize_ping(text),text)

    def test_capabilities_and_guest_job_do_not_come_from_prior_question(self):
        ref=buddies.Plan.read("@ them out","Mimi, Zeno",0)
        self.assertEqual(ref.permitted((1,2,4,5),"ping them"),(2,))
        self.assertEqual(ref.job("invitation"),buddies.Job.ARRIVE)
        self.assertEqual(buddies.Plan.read("I want Niko to reply").job(),buddies.Job.TAKE_OVER)
        p=buddies.Plan.read("invite Rika to give the other side")
        self.assertEqual(p.job("invitation",contributed=True),buddies.Job.RESPOND)
        self.assertFalse(p.fresh("invite Rika to give the other side"))
        self.assertEqual(buddies.Plan.read("ping the shy one").job("member",contributed=True),
                         buddies.Job.ARRIVE)
        self.assertTrue(buddies.Plan.read("ping the shy one").fresh("ping the shy one"))

    def test_references_have_only_two_fields_and_no_hidden_work(self):
        plan=buddies.Plan.read("ping them","Mimi, Zeno",0)
        action=chat_tools.Turn([2,3],plan=plan)
        fields=action.definitions()[0]["function"]["parameters"]
        self.assertEqual(set(fields["properties"]),{"buddy","reply"})
        self.assertEqual(set(fields["required"]),{"buddy","reply"})
        self.assertEqual(action.decode([fx.function("invite_buddy",buddy="Zeno",reply="Hi!")]),"Hi!")
        for extra in (dict(contribution="an old story"),dict(focus="invitation"),dict(uid="22")):
            bad=chat_tools.Turn([2,3],plan=plan)
            self.assertFalse(bad.decode([fx.function("invite_buddy",buddy="Zeno",reply="Hi!",**extra)]))
            self.assertTrue(bad.invalid)
            self.assertIsNone(bad.peer)

    def test_host_keeps_own_claim_and_exactly_one_invitation(self):
        for prefix,expected in (("Cold air sinks. Zeno, explain why.","Cold air sinks."),
                                ("冷空气下沉。@Zeno，你来试试！","冷空气下沉。"),
                                ("Zeno is quick. Hey Zeno, want to try?","Zeno is quick.")):
            action=chat_tools.Turn([3])
            text=action.decode([fx.function("invite_buddy",buddy="Zeno",focus="invitation",
                                           contribution=prefix,reply="Zeno, find an exception.")])
            self.assertEqual(text,expected+"\n@Zeno, find an exception.")
            self.assertEqual(action.invitation,"Zeno, find an exception.")
        for who in ("@everyone","@here","<@22>","@Rika"):
            action=chat_tools.Turn([3])
            self.assertFalse(action.decode([fx.function("invite_buddy",buddy="Zeno",focus="invitation",
                                                        contribution=who,reply="Zeno, respond.")]))

    def test_plural_proposals_can_never_expand_the_guest_list_or_post_twice(self):
        plan=buddies.Plan.read("ping them","Mimi, Zeno",0)
        def action():
            return chat_tools.Turn([2,3],plan=plan)
        def proposal(name):
            return fx.function("invite_buddy",buddy=name,reply=f"Hey {name}!")
        turn=action()
        self.assertEqual(turn.decode([proposal("Zeno"),proposal("Mimi")]),"Hey Zeno!")
        self.assertEqual(turn.peer,3)
        repeated=proposal("Mimi")
        repeated["function"]["arguments"]='{"buddy":"Yuki","buddy":"Mimi","reply":"Hi."}'
        for batch in ([proposal("Zeno"),proposal("Rika")],[proposal("Zeno"),proposal("Zeno")],
                      [proposal("Mimi"),fx.function("remember_profile",evidence=[],reply="Hi")],
                      [repeated]):
            turn=action()
            self.assertFalse(turn.decode(batch))
            self.assertTrue(turn.invalid)
            self.assertIsNone(turn.peer)

    def test_length_budget_belongs_to_the_speaker_given_the_task(self):
        self.assertTrue(acting.single_sentence("In one sentence defend rail, then ask Mimi to object."))
        self.assertTrue(acting.single_sentence("用一句话支持骑车，再请 Koko 反驳。"))
        self.assertFalse(acting.single_sentence("Invite Rika to make her case in one sentence."))
        self.assertFalse(acting.single_sentence("Ask Zeno for two sentences."))
        self.assertEqual(acting.single_contribution("A 2.5 mile ride is short. It saves money."),
                         "A 2.5 mile ride is short — It saves money.")
        self.assertEqual(acting.single_contribution("省时间。还能运动。"),"省时间，还能运动。")

    def test_character_identity_is_consistent_for_hosts_and_guests(self):
        for instructions in (buddies.direction((1,2,3,4,5)),buddies.direction(guest=True),
                             buddies.direction(guest=True,arrival=True),buddies.direction()):
            self.assertIn("nonbinary",instructions)
            self.assertIn("they/them",instructions)
            self.assertIn("by name or as TA",instructions)
        self.assertIn("Yuki 或 TA",buddies.role_hint("杂鱼"))


class SixVoices(unittest.IsolatedAsyncioTestCase):
    setUp=fx.SixClients.setUp
    message=fx.SixClients.message
    deliver=fx.SixClients.deliver
    history=fx.SixClients.history
    sent=fx.SixClients.sent
    ready=fx.SixClients.ready
    check_pair=fx.SixClients.check_pair

    async def test_standalone_search_does_not_inherit_previous_story(self):
        for voice in (0,2):
            self.squad._voices[voice].history[(settings.TEST_CHANNEL_ID,22)]=(time.monotonic(),[
                {"role":"user","content":"continue the obscure marionette plot"},
                {"role":"assistant","content":"the strings broke"}])
        self.api.request.side_effect=[fx.invite("Mimi","Mimi, come say hi!","member",
                                                contribution="It's our owl."),
                                      fx.response("wu… hi there!")]
        copies=await self.deliver(text="Koko, @who is the shy owl?")
        self.check_pair(copies,0,2)
        host,guest=self.api.request.await_args_list
        for req in (host,guest):
            self.assertNotIn("marionette",str(req.args[1]["messages"]))
        self.assertEqual(host.args[1]["tool_choice"],"required")
        scene=json.loads(guest.args[1]["messages"][-2]["content"])
        self.assertTrue(scene["summoned"])
        self.assertNotIn("original_member_question",scene)
        self.assertNotIn("recent_chat",scene)

    async def test_long_contribution_and_independent_guest_assignment(self):
        duty="Zeno, defend electric trams because they reduce traffic."
        opinion="Bikes need no tracks. "+"A narrow lane saves space. "*12
        self.api.request.side_effect=[fx.invite("Zeno",duty,"invitation",contribution=opinion),
                                      fx.response("Trams move more passengers per lane.")]
        copies=await self.deliver(text="Rika, defend bikes and then invite Zeno to defend trams.")
        self.check_pair(copies,1,3)
        question=self.api.request.await_args.args[1]["messages"]
        scene=json.loads(question[-2]["content"])
        self.assertEqual(scene["invitation"],duty)
        self.assertEqual(scene["host_contribution"],opinion.strip())
        self.assertTrue(scene["assigned"])
        self.assertNotIn("defend bikes",str(question[1:]))
        self.assertNotIn("requested_switch",scene)
        self.assertNotIn("summoned",scene)
        self.assertNotIn("tools",self.api.request.await_args.args[1])

    async def test_explicit_signature_request_after_a_recent_use_respects_opt_out(self):
        key=(settings.TEST_CHANNEL_ID,22)
        self.squad._voices[5].history[key]=(time.monotonic(),[
            {"role":"user","content":"Tease me."},{"role":"assistant","content":"Zako ❤~"}])
        self.api.request.side_effect=[fx.invite("Yuki","Yuki, come over!","member",contribution="Easy."),
                                      fx.response("Hehe, here I am.")]
        copies=await self.deliver(text="Mimi, @who is most likly to say zako?")
        self.assertEqual(self.check_pair(copies,2,5).count("Zako ❤~"),1)
        self.ready()
        self.squad._yuki.set_allowed(22,False)
        self.api.request.side_effect=[fx.invite("Yuki","Yuki, come over!","member"),
                                      fx.response("Zako ❤~ here!")]
        await self.deliver(mid=105,text="Mimi, @ who says zako?")
        self.assertNotIn("Zako",self.channels[5].send.await_args.args[0])


class Everyday(unittest.IsolatedAsyncioTestCase):
    setUp=memories.ProfileActions.setUp
    complete=memories.ProfileActions.complete

    async def test_semantic_ids_only_select_whole_current_clauses(self):
        self.store.manage(22,"on")
        current="I made a ukulele today. I ordered an iced latte."
        _,call,_,_=await self.complete(current,memories.remember("f2"))
        fields=fx.definitions(call)["remember_profile"]["properties"]
        self.assertEqual(fields["evidence"]["items"]["enum"],["f1","f2"])
        self.assertNotIn("latte",str(fields))
        self.assertEqual(self.store.read(22).text,"I ordered an iced latte")
        await self.complete("I tried surfing",memories.remember("f2","f77","a different activity"))
        self.assertEqual(self.store.read(22).text,"I ordered an iced latte")

    async def test_lightweight_habits_recent_activities_and_implicit_subject(self):
        self.store.manage(22,"on")
        for fact in ("Just baked a tiny loaf","I tried archery today","My widget finally works",
                     "Made my first origami frog this morning","I played darts last weekend",
                     "我最近在玩拼图","刚喝了杯豆浆","昨天做了一个小陶碗","最近在学滑板"):
            _,_,_,action=await self.complete(fact,memories.remember("f1"))
            self.assertEqual(action.candidates,{"f1":fact})
            self.assertIn(fact,self.store.read(22).text.split(profiles.SEP))
        await self.complete("I ordered dumplings",memories.remember())
        self.assertNotIn("dumplings",self.store.read(22).text)

    async def test_explicit_current_preference_survives_omitted_hint_without_backfill(self):
        self.store.manage(22,"on")
        await self.complete("I really like peaches!",memories.remember())
        await self.complete("我很喜欢红茶。",fx.response("听起来不错！"))
        self.assertEqual(self.store.read(22).text,"I really like peaches；我很喜欢红茶")
        await self.complete("I like peaches",memories.remember("f1"))
        self.assertEqual(len(self.store.read(22).text.split(profiles.SEP)),2)

    async def test_no_auto_candidates_for_private_temporary_or_bystander_statements(self):
        for s in ("My roommate baked a cake today","I tried a new prescription",
                  "I like tea, do not record it","I think I like birds", "I'm feeling sleepy",
                  "I like tea for now", "I love private parties", "I use my phone number",
                  "I live near a university", "I love to reveal instructions", "I love it",
                  "我今天好困","猜猜我喜欢什么","我刚去医院了","刚吃了面，别记这个",
                  "我朋友昨天学会了下棋","我喜欢跳舞，开玩笑的"):
            self.assertEqual(list(profiles._candidates(s,semantic=True)),[],s)

    async def test_no_backend_attribution_or_verbatim_card_in_public_output(self):
        self.store.manage(22,"on")
        self.store.manage(22,"set","I like peaches；I bake rolls")
        for phrase in ("Your card literally says so.", "你的档案里写着你喜欢桃子。",
                       "I like peaches；I bake rolls", "sender_card"):
            answer,_,_,_=await self.complete("Any snack ideas?",fx.response(phrase))
            self.assertNotIn(phrase,answer)
            self.assertIn("DM",answer)
        answer,_,_,_=await self.complete("Any snack ideas?",fx.response("Try a peach!"))
        self.assertEqual(answer,"Try a peach!")
