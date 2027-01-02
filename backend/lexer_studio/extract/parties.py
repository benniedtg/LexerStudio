"""The parties of a document: sibling objects that each have a `name` field, such as an invoice's vendor and bill_to,
or a lease's landlord and tenant. Each party's fields are asked for in their own call, and the model, told to find
"the vendor's" address or email, can take the most prominent one on the page, which may belong to the other party:
on a utility bill the vendor's address and email came from the customer's address window, the same lines as the
customer's own (on every run). Verification can't see this: the value is copied faithfully, from the wrong party.

A party's value that equals the other party's same field and is cited only from that party's lines (lines that print
its name or that its name was cited from, and not those of the party's own name) has no evidence of its own: it is
refused. It stays in `fields`, `unverified`, with `refused` naming the field it repeats, and never reaches `result`.

One party can also be read twice: a shop receipt names no customer, and the shop came back as the bill_to too. A party
with the other's name and nothing of its own, every value the other's from the same lines, is refused whole, when the
other has more, or as much and it is the customer with the name the document opens with, its issuer's. Not when its name
stands under its own heading ("Bill To"): then the copy is the other party's. Which of two names the model was surer
of says little: on the golden documents the right one lost 8 times in 23."""

import re
from typing import Any

from lexer_studio.extract.schema import CompiledSchema, LeafNode, ObjectNode
from lexer_studio.retrieval.answer import normalize
from lexer_studio.schema import Block

NAME = "name"  # the field that names a party
HEADING_CHARS = 40  # the longest block that may be the heading of the one below it
_WORD = re.compile(r"[^\W\d_]{4,}")
# What documents print over a customer: a party described with one of these may stand under any other.
_CUSTOMER = {"bill", "billed", "sold", "ship", "buyer", "customer", "client"}


def _leaves(node: ObjectNode) -> dict[str, LeafNode]:
    """The object's scalar leaves outside lists, by path below it (`address.street`)."""
    out: dict[str, LeafNode] = {}
    for child in node.children:
        if isinstance(child, LeafNode):
            out[child.path[len(node.path) + 1:]] = child
        elif isinstance(child, ObjectNode):
            out.update({f"{child.path[len(node.path) + 1:]}.{rel}": leaf for rel, leaf in _leaves(child).items()})
    return out


def _parties(node: ObjectNode) -> list[list[tuple[ObjectNode, dict[str, LeafNode]]]]:
    """Per object, each of its child objects that has a `name` field, with its leaves, when two or more have one."""
    out = []
    named = [
        (child, leaves) for child in node.children
        if isinstance(child, ObjectNode) and NAME in (leaves := _leaves(child))
    ]
    if len(named) > 1:
        out.append(named)
    for child in node.children:
        if isinstance(child, ObjectNode):
            out.extend(_parties(child))
    return out


def _verified(record: dict) -> bool:
    return record["status"] == "verified" and record["value"] is not None


def _cited(record: dict) -> list[str]:
    """The blocks of the record's evidence that passed (verify_field's rule)."""
    return [e["block_id"] for e in record["evidence"] if e["match"] is not None and e["value_check"] in ("match", "n/a")]


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return normalize(a) == normalize(b)
    return type(a) is type(b) and a == b


class _Party:
    """A party's name as read, and how to tell its lines: the blocks its name was cited from, or that print it."""

    def __init__(self, record: dict, blocks: dict[str, Block]):
        named = _verified(record) and isinstance(record["value"], str) and normalize(record["value"])
        self.name = normalize(record["value"]) if named else None
        self.blocks = set(_cited(record)) if named else set()
        self._blocks = blocks

    def owns(self, block_id: str) -> bool:
        if self.name is None:
            return False
        block = self._blocks.get(block_id)
        return block_id in self.blocks or (block is not None and self.name in normalize(block.content))


def check_parties(compiled: CompiledSchema, records: dict[str, dict], blocks: dict[str, Block]) -> None:
    """Refuses, in `records`, each party value that only repeats another party's (see the module's docstring)."""
    for siblings in _parties(compiled.root):
        for party, own in siblings:
            opens = next(iter(blocks), None) in _cited(records[own[NAME].path])
            for sibling, other in siblings:
                if other is own:
                    continue
                tied = opens and _is_customer(party) and not _is_customer(sibling)
                if _is_copy(own, other, records, tied) and not _headed(party, own, records, blocks):
                    for rel, leaf in own.items():
                        if _verified(records[leaf.path]):
                            _refuse(records[leaf.path], other[rel].path)
        for _, own in siblings:
            mine = _Party(records[own[NAME].path], blocks)
            for _, other in siblings:
                if other is own:
                    continue
                theirs = _Party(records[other[NAME].path], blocks)
                if theirs.name is None or theirs.name == mine.name:
                    continue
                for rel, leaf in own.items():
                    if rel == NAME or rel not in other:
                        continue
                    record, repeated = records[leaf.path], records[other[rel].path]
                    if not (_verified(record) and _verified(repeated) and _same(record["value"], repeated["value"])):
                        continue
                    cited = _cited(record)
                    if cited and all(theirs.owns(b) and not mine.owns(b) for b in cited):
                        _refuse(record, other[rel].path)


def _is_customer(party: ObjectNode) -> bool:
    """By its key alone: a vendor's description may say "not the customer"."""
    return bool(_words(party.path.split(".")[-1].replace("_", " ")) & _CUSTOMER)


def _is_copy(own: dict[str, LeafNode], other: dict[str, LeafNode], records: dict[str, dict], tied: bool) -> bool:
    """Whether a party, its name included, has only values of the other's, from the same lines, and the other has more
    (`tied`: or as many)."""
    mine = {rel: r for rel, leaf in own.items() if _verified(r := records[leaf.path])}
    theirs = {rel: r for rel, leaf in other.items() if _verified(r := records[leaf.path])}
    return NAME in mine and len(mine) < len(theirs) + tied and all(
        rel in theirs and _same(r["value"], theirs[rel]["value"]) and set(_cited(r)) <= set(_cited(theirs[rel]))
        for rel, r in mine.items()
    )


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold()))


def _headed(party: ObjectNode, own: dict[str, LeafNode], records: dict[str, dict], blocks: dict[str, Block]) -> bool:
    """Whether the party's name was read under a heading of its own: a word of its key, title or description, or for a
    customer any word that heads one, in the short block above the name's or in the name's block before the name."""
    words = _words(f"{party.path.split('.')[-1].replace('_', ' ')} {party.title or ''} {party.description or ''}")
    if words & _CUSTOMER:
        words |= _CUSTOMER
    record, order = records[own[NAME].path], list(blocks)
    for cited in _cited(record):
        at = order.index(cited)
        above = blocks[order[at - 1]].content if at else ""
        before = normalize(blocks[cited].content).partition(normalize(record["value"]))[0]
        if words & (_words(before) | (_words(above) if len(above) <= HEADING_CHARS else set())):
            return True
    return False


def _refuse(record: dict, repeated: str) -> None:
    record["status"] = "unverified"
    record["confidence"] = "low"
    if record["granular_confidence"].get("weakest") is None:
        record["granular_confidence"]["weakest"] = "extract"
    record["refused"] = {"reason": "other_party", "same_as": repeated}
