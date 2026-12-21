"""One model turn may propose a peer and facts. This module cannot send or write."""
from __future__ import annotations

import json
import re

import cast


_REPLY = {
    "type":"string",
    "description":("Your complete, natural public chat reply in character and in the member's language. "
                   "No tool, profile, storage or system commentary, no IDs, no other speaker's lines."),
}
_EVIDENCE = {
    "type":"array", "items":{"type":"string"}, "maxItems":3,
    "description":("Use [] for no memory. Otherwise supply up to three complete verbatim clauses from the FINAL member message only, "
                   "each a stable first-person preference, hobby, skill, learning goal or project. "
                   "No inferred wording, quotes, jokes, questions, moods, temporary or sensitive facts."),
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


class Turn:
    """Capabilities are fixed by the caller, never by model-supplied identifiers."""
    def __init__(self, available=()):
        self.available = {cast.EN[i]:i for i in available if type(i) is int and 0<=i<len(cast.EN)}
        self.memory = False
        self.peer = None
        self.focus = None
        self.choice = None
        self.evidence = ()
        self.replaces = ""
        self.invalid = False

    def definitions(self):
        tools=[]
        facts={"evidence":_EVIDENCE,"replaces":_REPLACE} if self.memory else {}
        if self.available:
            tools.append(_function("invite_buddy",
                "Have ONE online AI Buddy actually join the conversation. You may initiate this yourself. "
                "Use for a requested guest, a handoff, a friendly challenge, a collaborator or a second view. "
                "Give your own contribution and address the guest naturally by name in reply. "
                "A mere reference to a person does not require a call.",
                {"buddy":{"type":"string","enum":list(self.available)},
                 "focus":{"type":"string","enum":["member","invitation"],
                          "description":"member if answering the human's request, invitation if reacting to your line."},
                 "reply":_REPLY, **facts},
                ["buddy","focus","reply"]+(["evidence"] if self.memory else [])))
        if self.memory:
            tools.append(_function("remember_profile",
                "Use for a lasting interest, project, regular activity, favorite or preference even if casually "
                "stated or expressed indirectly. Save the full first-person clause and reply naturally. "
                "Use an empty evidence array to reply without saving anything when uncertain or when the "
                "message is hearsay, speculation, roleplay, a temporary situation, a question or private. "
                "If also inviting a teammate, use invite_buddy with evidence instead.",
                {"reply":_REPLY, **facts},["evidence","reply"]))
        return tools

    def decode(self, calls):
        """Parse one complete call, fail closed on invalid or ambiguous routing."""
        self.invalid=True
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
            args=json.loads(raw)
        except (ValueError,RecursionError):
            return ""
        spec=next((t["function"]["parameters"] for t in self.definitions()
                   if t["function"]["name"]==name),None)
        if (not spec or not isinstance(args,dict) or not set(spec["required"]).issubset(args)
                or not set(args).issubset(spec["properties"])):
            return ""
        line=args["reply"]
        if (not isinstance(line,str) or not line.strip() or len(line)>3000
                or re.search(r"<[@#]|@everyone|@here|\[\[|sender_card|profile_note|tool_calls",line,re.I)):
            return ""
        peer=focus=None
        if name=="invite_buddy":
            who=args["buddy"]
            focus=args["focus"]
            if not isinstance(who,str) or who not in self.available or focus not in ("member","invitation"):
                return ""
            peer=self.available[who]
        evidence=args.get("evidence",[])
        replaces=args.get("replaces","")
        if (not isinstance(evidence,list) or len(evidence)>3
                or not all(isinstance(s,str) and 0<len(s)<=1000 for s in evidence)
                or not isinstance(replaces,str) or (replaces and len(evidence)!=1)):
            return ""
        self.peer,self.focus=peer,focus
        self.choice=name
        self.evidence,self.replaces=tuple(evidence),replaces
        self.invalid=False
        return line.strip()
