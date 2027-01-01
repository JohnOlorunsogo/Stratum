"""Looks at every answer before a person sees it. All of it is plain code: the same every time.

Shape is the first sensor, and stands in `decide` in core/ai/talk.py: an answer in another form gets
no further. These here say what is wrong in words for the model, which then has another try.

What we write here is public. So none of this keeps out someone who has read it: a draft is never
more than a text that one person sees, who may see all that is in it.
"""

import re
import unicodedata
from collections.abc import Awaitable, Callable, Collection, Iterator, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from pydantic import BaseModel

from core.ai.facts import (
    PLACEHOLDER,
    Fact,
    Piece,
    Sentence,
    Source,
    clean,
    pieces,
    rests_on,
    sentences,
)

type Sensor = Literal["shape", "sources", "numbers", "links", "quotes", "people"]
# With the values filled in, in characters. Also keeps every check below quick
_LONGEST = 2_000


@dataclass(frozen=True)
class Fault:
    sensor: Sensor
    part: str
    n: int
    # For the model. It never repeats what was written
    says: str


# --- sources --------------------------------------------------------------------


def _sources(s: Sentence, facts: Mapping[str, Fact], hidden: Collection[Source]) -> Iterator[str]:
    """`hidden` are those that the asker may no longer see."""
    named = rests_on(s)
    if not named:
        yield "It names no source. Name the facts it rests on, or leave the sentence out."
    if any(id not in facts for id in named):
        yield "It names a source that you were not given. Name only ids of facts, such as F1."
    if gone := [id for id in named if id in facts and facts[id].source in hidden]:
        yield f"{', '.join(gone)} can no longer be used."


# --- numbers --------------------------------------------------------------------

# "One" is left out: it is far more often no figure. So are vague words such as "several"
_IN_WORDS = re.compile(
    r"\b(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|(?:thir|four|fif|six|seven|eigh|nine)teen"
    r"|(?:twen|thir|for|fif|six|seven|eigh|nine)ty"
    r"|hundreds?|thousands?|millions?|billions?|dozens?|half|halved|twice"
    r"|doubled?|doubling|tripled?|tripling|per ?cent"
    r"|(?:an?|one)[ -](?:third|quarter|fifth|sixth|seventh|eighth|ninth|tenth)(?= (?:of|is|are|was"
    r"|were|has|have)\b))\b",
    re.IGNORECASE,
)


def _is_figure(c: str) -> bool:
    # Digits of any script, numbers such as Ⅳ, and signs of money
    return unicodedata.category(c) in ("Nd", "Nl", "No", "Sc") or c in "%‰"


def _there(s: Sentence, facts: Mapping[str, Fact]) -> str:
    """The placeholders of the facts it names: our words, so nothing of the answer is in it."""
    found = [f"{{{id}.{name}}}" for id in rests_on(s) if id in facts for name in facts[id].values]
    return f" Its facts have {', '.join(found[:12])}." if found else ""


def _numbers(s: Sentence, facts: Mapping[str, Fact]) -> Iterator[str]:
    # As it was written: a placeholder that only looks like one would not be filled in
    rest = PLACEHOLDER.sub(" ", s.text)
    # Both, because Ⅳ is a figure only until it becomes IV
    rest += _alike(rest)
    if any(map(_is_figure, rest)) or _IN_WORDS.search(rest):
        yield (
            "It holds a figure that you wrote yourself. Use a placeholder instead, or leave"
            " the sentence out."
            f"{_there(s, facts)}"
        )
    if any(
        m[1] in facts and m[2] not in facts[m[1]].values for m in PLACEHOLDER.finditer(s.text)
    ) or set("{}") & set(rest):
        yield f"It holds a placeholder that does not exist.{_there(s, facts)}"
    for m in PLACEHOLDER.finditer(s.text):
        before, after = s.text[: m.start()][-1:], s.text[m.end() :][:1]
        # "{F1.days}0", "-{F1.days}" or "{F1.days}{F1.tasks}" would be another figure
        if (before.isalnum() or before in tuple("}-\u2212+.,_")
                or after.isalnum() or after in tuple("{_")):  # fmt: skip
            yield "A placeholder needs a space before it, and nothing may be attached to it."
            break


# --- links ----------------------------------------------------------------------

# They look like the name of a site, and no site can have such a name
_ENDINGS = (
    "js|ts|jsx|tsx|json|css|html?|xml|ya?ml|sql|csv|txt|pdf|docx?|xlsx?|pptx?|png|jpe?g|gif|svg"
    "|webp|psd|indd|eps|tiff?|mp3|mp4|wav"
)
_LINK = re.compile(
    rf"""
    (?P<bare>
        # An address for email
        (?<![^\s@<>()"',;:])[^\s@<>()"',;:]+@(?:[\w-]+\.)+[^\W\d_]{{2,}}
      | (?<![\w.@-])(?:[\w-]+\.)+(?!(?:{_ENDINGS})\b(?!/|\.\w))(?:[^\W\d_]{{2,}}|xn--[\w-]+)
        (?![\w-]|\.\w)
    )(?P<more>(?::\d+)?(?:[/?\#]\S*)?)
    | [a-z][a-z0-9+.-]{{0,30}}://\S*
    | (?<![^\s("'\[<])//\S+
    | \b(?:mailto|tel|sms|data|javascript|vbscript|file|blob):[^\s]+
    | \b\d+(?:\.\d+){{3}}(?::\d+)?[/?\#]\S*
    # A link or a picture in Markdown, and anything in HTML
    | \]\s?[(\[]
    | <\s*[/!]?[a-z]
    """,
    re.IGNORECASE | re.VERBOSE,
)


def _links(filled: list[Piece]) -> Iterator[str]:
    """It looks at the text as people will see it. A value may name a site, such as a task "Launch
    example.com", as long as nothing else belongs to that name: then it carries nothing out."""
    whole = "".join(p.text for p in filled)
    inside, at = [], 0
    for p in filled:
        if p.ours:
            inside.append((at, at + len(p.text)))
        at += len(p.text)
    for m in _LINK.finditer(whole):
        named = m["bare"] and not m["more"]
        if named and any(a <= m.start() and m.end() <= b for a, b in inside):
            continue
        yield (
            "It holds a link or an address. Leave it out. If it comes from a placeholder, describe"
            " the thing in other words."
        )
        return


# --- quotes ---------------------------------------------------------------------

# Stands for a value while we look. `clean` lets no such character through
_V = "\ue001"
_MARK = '"\u201c-\u201f\u00ab\u00bb\u2039\u203a\u300c-\u300f\u301d-\u301f'
_QUOTED = re.compile(rf"[{_MARK}]([^{_MARK}]*)[{_MARK}]")
# These are apostrophes too: only where a word begins and another ends are they quotation marks
_SINGLE = re.compile(rf"(?<![\w{_V}])['`\u2018\u201a](?=\S)(.+?)(?<=\S)['`\u2018\u2019](?!\w)")
_AROUND = " .,;:!?"


def _titles(s: Sentence, facts: Mapping[str, Fact]) -> set[str]:
    """What may stand in quotation marks: a value, or the first sentence of one. Any other part
    could say something else: "Client agrees" of "Client agrees to nothing"."""
    found = {_V}
    for value in (v for id in rests_on(s) if id in facts for v in facts[id].values.values()):
        whole = _alike(clean(value)).casefold()
        found |= {whole.strip(_AROUND), re.split(r"[.!] ", whole, maxsplit=1)[0].strip(_AROUND)}
    return found - {""}


def _quotes(s: Sentence, facts: Mapping[str, Fact], seen: list[Piece]) -> Iterator[str]:
    """In quotation marks stand titles, and a model that writes one itself may write one that does
    not exist. Without the marks we cannot tell a title from other words."""
    # One that is not there was told of already
    text = "".join(_V if p.ours else PLACEHOLDER.sub(_V, p.text) for p in seen)
    known = _titles(s, facts)

    def left(m: re.Match[str]) -> str:
        return " " if m[1].casefold().strip(_AROUND) in known else m[0]

    if re.search(f"[{_MARK}]", _QUOTED.sub(left, text)) or _SINGLE.search(_SINGLE.sub(left, text)):
        yield (
            "It has words in quotation marks that are no title of a fact it names. Between two"
            " marks put one placeholder and nothing else, or leave the sentence out."
            f"{_there(s, facts)}"
        )


# --- people ---------------------------------------------------------------------

# Stands for a person while we look. `clean` lets no such character through
_P = "\ue000"
_ROLE = re.compile(
    r"\b(?:(?:the|our|a|an|this|that)\s+)?(?:(?:he|she)|(?:colleague|co-?worker|team-?mate"
    r"|team member|employee|freelancer|contractor|developer|designer|engineer|copywriter"
    r"|strategist|consultant|(?:project|account) manager|assignee|intern)s?)\b(?!-)",
    re.IGNORECASE,
)
_HOW = (
    r"(?:slow(?:er|est)?|fast(?:er|est)?|quick(?:er|est)?|lazy|careless|sloppy|(?:un)?reliable"
    r"|(?:in)?competent|weak(?:er|est)?|strong(?:er|est)?|poor|bad|worse|worst|better|best|great"
    r"|good|excellent|brilliant|outstanding|talented|(?:un)?productive|(?:in)?efficient"
    r"|hard-?\s?working|diligent|disorgani[sz]ed|(?:in)?experienced|(?:un)?motivated"
    r"|(?:un)?professional)"
)
_STATE = (
    r"(?:late|behind(?!\s+(?:the|this|that|it)\b)|struggling|under-?performing|out-?performing"
    r"|lagging|falling behind|slacking|failing)"
)
_BE = (
    r"(?:is|are|was|were|has been|have been|had been|remains?|remained|seems?|seemed|appears?"
    r"|appeared|looks?|looked)(?:n['\u2019]t)?"
)
_ADVERB = (
    r"(?:\w+ly|very|too|quite|again|often|always|not|never|so|still|also|more|less|most|least"
    r"|rather|the|a|an|our|one of|by far)"
)
_JUDGES = [
    re.compile(p.replace("P", _P), re.IGNORECASE)
    for p in (
        # "P is always slow", but not "the task by P is late"
        r"(?<!\bby )(?<!\bof )(?<!\bfrom )(?<!\bwith )(?<!\bfor )(?<!\bto )"
        rf"P,?\s+(?:who\s+)?{_BE}\s+(?:{_ADVERB}\s+)*(?:{_HOW}|{_STATE})(?![\w-])",
        # "our best P"
        rf"\b{_HOW}\s+P",
        r"P\s+(?:(?:\w+ly|always|often|still|also|never)\s+)*(?:struggle[sd]?|under-?perform(?:s|ed)?"
        r"|out-?perform(?:s|ed)?|lag(?:s|ged)?|falls? behind|fell behind|slack(?:s|ed)?"
        r"|disappoint(?:s|ed)?|excel(?:s|led)?|keeps? (?:missing|forgetting|delaying|failing))\b",
        r"P\s+(?:always|often|constantly|repeatedly|again|regularly)\s+(?:miss(?:es|ed)?"
        r"|fail(?:s|ed)?|delay(?:s|ed)?|forgets?|forgot)\b",
        r"P\s+(?:works?|worked|delivers?|delivered|performs?|performed)\s+(?:\w+\s+)?"
        r"(?:slowly|poorly|badly|well|faster|slower|better|worse|harder)\b",
        rf"P\s+(?:did|does|is doing|has done)\s+(?:an?\s+)?(?:\w+\s+)?{_HOW}\s+(?:job|work)\b",
        rf"P['\u2019]s?\s+(?:{_HOW}\s+(?:job|work|performance|attitude|effort)"
        r"|performance|productivity|attitude|work ethic|pace)\b",
        # One beside another
        r"P[^.;!?]*\b(?:than|unlike|compared (?:to|with)|versus|vs)\s+(?:by\s+)?P",
        r"P[^.;!?]*\bthan (?:any|every|all|most)(?:one|body)?(?: the)? others?\b",
        r"P[^.;!?]*\bthan (?:any|every)(?:one|body) else\b",
        r"P[^.;!?]*\bthe (?:fewest"
        r"|(?:most|least) (?:tasks|hours|work|time|changes|mistakes|bugs))\b",
        r"P\s+(?:ranks?|ranked|comes?|came)\s+(?:first|last|highest|lowest|top|bottom"
        r"|ahead of P)\b",
        r"\b(?:top|best|low|poor|weak|strong|star|worst|high)[- ]performers?\b",
        r"\b(?:weakest|strongest) (?:member|link)\b",
        r"P of the (?:week|month|year)\b",
        r"\bunlike P",
    )
]


def _names(facts: Mapping[str, Fact], people: Collection[str]) -> re.Pattern[str] | None:
    """Of these people and of those in the facts, whole and by their first name."""
    names: set[str] = set()
    for name in [*people, *(f.values[of] for f in facts.values() for of in f.people)]:
        whole = _alike(clean(name))
        names |= {n for n in (whole, whole.partition(" ")[0]) if len(n) > 1}
    if not names:
        return None
    longest_first = sorted(names, key=len, reverse=True)
    return re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, longest_first))})(?!\w)")


def _people(text: str, names: re.Pattern[str] | None) -> Iterator[str]:
    """Only what is obvious, and only in English. It knows people by their names and by a few words
    such as "designer"."""
    if names:
        text = names.sub(_P, text)
    text = _ROLE.sub(_P, text)
    if any(p.search(text) for p in _JUDGES):
        yield "It judges or compares people. Write about the work instead, or leave it out."


# --- all of them ----------------------------------------------------------------


def _alike(text: str) -> str:
    """So that letters which only look different are the same."""
    return unicodedata.normalize("NFKC", text.replace("\u200c", "").replace("\u200d", ""))


def _faults(
    s: Sentence,
    facts: Mapping[str, Fact],
    names: re.Pattern[str] | None,
    hidden: Collection[Source],
) -> Iterator[tuple[Sensor, str]]:
    # As people will see it
    seen = [Piece(_alike(p.text), p.ours) for p in pieces(s.text, facts)]
    whole = "".join(p.text for p in seen)
    if len(whole) > _LONGEST:
        yield "shape", "With its values it is far too long. Use fewer placeholders."
        return
    checks: tuple[tuple[Sensor, Iterator[str]], ...] = (
        ("sources", _sources(s, facts, hidden)),
        ("numbers", _numbers(s, facts)),
        # A placeholder that is not there looks like the name of a site, and was told of already
        (
            "links",
            _links([p if p.ours else replace(p, text=PLACEHOLDER.sub(" ", p.text)) for p in seen]),
        ),
        ("quotes", _quotes(s, facts, seen)),
        ("people", _people(whole, names)),
    )
    for sensor, found in checks:
        for says in found:
            yield sensor, says


async def check(
    draft: BaseModel,
    facts: Mapping[str, Fact],
    sees: Callable[[Collection[Source]], Awaitable[Collection[Source]]],
    people: Collection[str],
) -> list[Fault]:
    """Everything that is wrong with it. `sees` says which of these the asker may see right now.
    `people` are the names of those it could speak of, also when no fact holds them: a text that
    the model read may have named them."""
    placed = list(sentences(draft))
    named = {facts[id].source for p in placed for id in rests_on(p.sentence) if id in facts}
    hidden = named - set(await sees(named)) if named else set()
    names = _names(facts, people)
    return [
        Fault(sensor, p.part, p.n, says)
        for p in placed
        for sensor, says in _faults(p.sentence, facts, names, hidden)
    ]


def told(faults: list[Fault]) -> str:
    """One message to the model with all of it."""
    lines = [f"- `{f.part}`, sentence {f.n}: {f.says}" for f in faults]
    return "\n".join(
        ["This cannot be used yet. Correct it, and write the whole answer again.", *lines]
    )
