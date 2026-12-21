"""One model turn may propose a peer and facts. This module cannot send or write."""
from __future__ import annotations

import json
import re

import acting
import buddies
import cast


_REPLY = {
    "type":"string",
    "description":("Your complete, natural public chat reply in character and in the member's language. "
                   "No tool, profile, storage or system commentary, no IDs, no other speaker's lines."),
}
_EVIDENCE = {
    "type":"array", "items":{"type":"string"}, "maxItems":3,
    "description":("Choose up to three IDs from the current profile_candidates. Use [] if none. "
                   "Keep small everyday facts too, such as a snack, hobby, routine, recent creation or small achievement. "
                   "No guesses, quotes, roleplay, questions, moods, unrelated people or sensitive facts."),
}
_REPLACE = {
    "type":"string",
    "description":("Optional. Only for an explicit correction of the same preference, copy the single "
                   "outdated entry verbatim from sender_card. Omit for independent or additional interests."),
}


def _function(name, description, fields, required):
    return {"type":"function","function":{
        "name":name, "description":description,
        "parameters":{"type":"object", "properties":fields, "required":required,
                      "additionalProperties":False}}}


def _unique(pairs):
    values=dict(pairs)
    if len(values)!=len(pairs):
        raise ValueError("Repeated tool field")
    return values


class Turn:
    """Capabilities are fixed by the caller, never by model-supplied identifiers."""
    def __init__(self, available=(), *, plan=None, referent=None):
        self.available = {cast.EN[i]:i for i in available if type(i) is int and 0<=i<len(cast.EN)}
        self.plan=plan or buddies.Plan()
        self.referent=referent
        self.contribution=""
        self.invitation=""
        self._greetings={}
        self.single_sentence=False
        self.memory = False
        self.candidates={}
        self.peer = None
        self.focus = None
        self.choice = None
        self.evidence = ()
        self.replaces = ""
        self.invalid = False

    @property
    def directed(self):
        return bool(self.available and self.plan.explicit and (self.plan.choices
                    or self.plan.target in self.available.values()))

    def prepare(self,voice,question):
        """Prepare visible lines for explicit calls, never for voluntary invitations."""
        self.single_sentence=acting.single_sentence(question)
        self._greetings={}
        if self.plan.intent==buddies.Intent.INVITE and not self.plan.host_clause:
            self._greetings={name:buddies.call_line(voice,index,question)
                             for name,index in self.available.items() if index!=voice}

    @property
    def arrival_line(self):
        """Only an independently resolved member request survives invalid model data."""
        if self.plan.arrival_only and tuple(self.available.values())==(self.plan.target,):
            return self._greetings.get(cast.EN[self.plan.target],"")
        return ""

    def definitions(self):
        tools=[]
        evidence=dict(_EVIDENCE)
        if self.candidates:
            evidence["items"]={"type":"string","enum":list(self.candidates)}
        facts={"evidence":evidence,"replaces":_REPLACE} if self.memory else {}
        if self.available:
            task={} if self.plan.call_only else {
                "focus":{"type":"string","enum":["member","invitation"],
                         "description":"invitation for a specific job or challenge; member for a simple summons."},
                "contribution":{"type":"string","description":(
                    "Your own visible answer to the member only. Do not address the guest in this field. "
                    "Complete your part in your voice. A claim needs an actual reason, a joke a punchline. "
                    "For a simple summons leave it empty.")}}
            tools.append(_function("invite_buddy",
                "Have ONE online AI Buddy actually join the conversation. You may initiate this yourself. "
                "Use for a requested guest, a handoff, a friendly challenge, a collaborator or a second view. "
                "Separate your work from the guest's. Complete your own part before calling the guest. "
                "A mere reference to a person does not require a call.",
                {"buddy":{"type":"string","enum":list(self.available)},
                 **task,
                 "reply":{"type":"string","description":(
                     "Visible invitation addressed directly to the selected buddy. Give ONLY their part, "
                     "self-contained and unambiguous. Name the side or job they should take. "
                     "No answer on their behalf, IDs, other mentions, or private notes.")}, **facts},
                ["buddy","reply"]+([] if self.plan.call_only else ["focus"])+
                (["contribution"] if self.plan.host_clause else [])+
                (["evidence"] if self.memory else [])))
        if self.memory and not self.directed:
            tools.append(_function("remember_profile",
                "Select candidate IDs for the sender's everyday preferences, small milestones, activities and projects. "
                "Casual and indirect details count. Reply naturally. "
                "Use an empty evidence array to reply without saving anything when uncertain or when the "
                "message is hearsay, speculation, roleplay, a fleeting mood, a question or private. "
                "If also inviting a teammate, use invite_buddy with evidence instead.",
                {"reply":_REPLY, **facts},["evidence","reply"]))
        return tools

    def decode(self, calls):
        """Parse one complete call, fail closed on invalid or ambiguous routing."""
        self.invalid=True
        # Some providers fan out a plural request. A confirmed shortlist is
        # the only case in which multiple legitimate alternatives are allowed.
        # Validate all proposals independently before selecting one. Never
        # combine any text, capabilities or memory changes across calls.
        if (self.plan.intent==buddies.Intent.REFER and not self.memory
                and isinstance(calls,list) and 1<len(calls)<=len(self.available)):
            proposed=set()
            for proposal in calls:
                candidate=Turn(tuple(self.available.values()),plan=self.plan)
                if (not candidate.decode([proposal]) or candidate.peer in proposed
                        or candidate.peer not in self.plan.choices):
                    return ""
                proposed.add(candidate.peer)
            calls=calls[:1]
        if not isinstance(calls,list) or len(calls)!=1 or not isinstance(calls[0],dict):
            return ""
        call=calls[0]
        fn=call.get("function")
        if call.get("type")!="function" or not isinstance(fn,dict):
            return ""
        name=fn.get("name")
        raw=fn.get("arguments")
        if not isinstance(raw,str) or not 1<=len(raw)<=12000:
            return ""
        try:
            args=json.loads(raw,object_pairs_hook=_unique)
        except (ValueError,RecursionError):
            return ""
        spec=next((t["function"]["parameters"] for t in self.definitions()
                   if t["function"]["name"]==name),None)
        if name=="invite_buddy" and self._greetings and isinstance(args,dict):
            # Some providers return just a selection for a summons. The local
            # line carries no model content and the normal schema checks below
            # still apply to the recipient, extra fields and memory evidence.
            if self.arrival_line:
                args.setdefault("focus","member")
            who=args.get("buddy")
            if (isinstance(who,str) and who in self._greetings
                    and args.get("focus")=="member" and not args.get("contribution")):
                args.setdefault("reply",self._greetings[who])
        if name=="invite_buddy" and self.plan.call_only and isinstance(args,dict):
            # Accept old provider responses only when the extra fields are inert.
            if args.get("focus")=="member":
                args.pop("focus")
            if args.get("contribution")=="":
                args.pop("contribution")
        if (not spec or not isinstance(args,dict) or not set(spec["required"]).issubset(args)
                or not set(args).issubset(spec["properties"])):
            return ""
        line=args["reply"]
        if (not isinstance(line,str) or not line.strip() or len(line)>3000
                or re.search(r"<[@#]|@everyone|@here|\[\[|sender_card|profile_(?:note|candidates)|tool_calls",line,re.I)):
            return ""
        peer=focus=None
        contribution=""
        if name=="invite_buddy":
            who=args["buddy"]
            focus=args.get("focus","member")
            if not isinstance(who,str) or who not in self.available or focus not in ("member","invitation"):
                return ""
            peer=self.available[who]
            contribution=args.get("contribution","")
            if (not isinstance(contribution,str) or len(contribution)>1200 or len(line)>480
                    or re.search(r"\[\[|<[@#:]|@everyone|@here|sender_card|profile_(?:note|candidates)|tool_calls",contribution,re.I)
                    or re.search(r"[\x60]|(?:^|\n)\s*>",line)):
                return ""
            contribution=buddies.host_part(contribution,peer)
            if (self.plan.host_clause and not contribution) or re.search(r"[@＠]",contribution):
                return ""
            if self.single_sentence:
                contribution=acting.single_contribution(contribution)
        evidence=args.get("evidence",[])
        replaces=args.get("replaces","")
        if (not isinstance(evidence,list) or len(evidence)>3
                or not all(isinstance(s,str) and 0<len(s)<=1000 for s in evidence)
                or not isinstance(replaces,str) or (replaces and len(evidence)!=1)):
            return ""
        self.peer,self.focus=peer,focus
        self.contribution=contribution
        self.choice=name
        # Accept an exact source quote from older providers too. The store
        # revalidates every selection against this same human message.
        self.evidence=tuple(self.candidates.get(item,item) for item in evidence)
        self.replaces=replaces
        self.invalid=False
        if peer is not None:
            # Both parts are public. No invisible agent-to-agent instructions.
            invite=buddies.render_invitation(line,(peer,),peer=peer)
            self.invitation=buddies.plain(invite)
            if contribution:
                return contribution+"\n"+invite
        return line.strip()
