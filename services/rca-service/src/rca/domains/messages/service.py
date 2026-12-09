"""A conversation with an agent: saving what was said, paging it back with the answers to its
cards, and the history the model gets."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from rca.core.errors import Conflict, NotFound
from rca.core.ids import parse_uuid
from rca.core.paging import keyset_page
from rca.domains.agents import repository as agents
from rca.domains.agents.service import MISSING_AGENT
from rca.domains.messages import repository
from rca.domains.messages.schemas import (
    MessageIn,
    MessagePage,
    MessagesDeleted,
    MessageView,
    ModelContext,
    ModelRow,
)
from rca.domains.messages.schemas_cards import ChatCard

ALREADY_ANSWERED = "You've already answered this request."
MISSING_APPROVAL = "This approval no longer exists."
# How long the web app seals an approval for. Only cards saved before they carried `expiresAt`
# fall back to it, counted from their message. That is an upper bound: the token was sealed
# while the reply was streaming, so a card was usually due a little before its message was saved.
LEGACY_APPROVAL_LIFETIME = timedelta(minutes=30)

Card = dict
log = structlog.get_logger()
_CARD = TypeAdapter(ChatCard)


async def _owned_agent(conn: AsyncConnection, user_id: str, agent_id: str) -> UUID:
    found = parse_uuid(agent_id)
    if found is None or await agents.find_agent(conn, user_id, found) is None:
        raise NotFound(MISSING_AGENT)
    return found


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _stored_card(card) -> Card:
    """The card as the web app sent it: no field it left out gains a null, and an outcome is
    never saved because it is worked out again on every read."""
    stored = card.model_dump(mode="json", by_alias=True, exclude_unset=True)
    stored.pop("outcome", None)
    return stored


def _row(item: MessageIn) -> dict:
    return {
        "role": item.role,
        "content": item.content,
        "display": item.display,
        "attachments": item.attachments,
        "steps": item.steps,
        "logins": [login.model_dump(mode="json", by_alias=True) for login in item.logins],
        "cards": [_stored_card(card) for card in item.cards],
        "work_log": item.work_log,
        "failed": item.failed,
        "touched_private_data": item.touched_private_data,
    }


async def save_messages(
    engine: AsyncEngine, user_id: str, agent_id: str, items: list[MessageIn]
) -> None:
    async with engine.begin() as conn:
        found = await _owned_agent(conn, user_id, agent_id)
        await repository.insert_messages(conn, user_id, found, [_row(item) for item in items])


def _part(card: object, key: str) -> dict | None:
    """`card[key]` when both are objects. A saved card is read as it is stored, so anything may be
    missing or malformed here."""
    part = card.get(key) if isinstance(card, dict) else None
    return part if isinstance(part, dict) else None


def _part_id(card: object, kind: str, key: str, *, target: str | None = None) -> str | None:
    """The id of the payload under `key` of a card of this kind (and target), or None."""
    if not isinstance(card, dict) or card.get("kind") != kind:
        return None
    part = _part(card, key)
    if part is None or not isinstance(part.get("id"), str):
        return None
    return part["id"] if target is None or part.get("target") == target else None


def _cards_of(row: Row) -> list[Card]:
    """The saved cards, each approval with an expiry (a card saved without one expires
    `LEGACY_APPROVAL_LIFETIME` after its message)."""
    cards = list(row.cards) if isinstance(row.cards, list) else []
    for card in cards:
        approval = _part(card, "approval") if _part_id(card, "approval", "approval") else None
        if approval is not None and "expiresAt" not in approval:
            approval["expiresAt"] = _iso(row.created_at + LEGACY_APPROVAL_LIFETIME)
    return cards


def _without_token(card: dict) -> dict:
    """An unreadable card is handed on as stored, but never with a sealed approval token."""
    if "token" in card:
        card["token"] = ""
    approval = _part(card, "approval")
    if approval is not None and "token" in approval:
        approval["token"] = ""
    return card


def _readable(row: Row, cards: list[Card], *, keep_unreadable: bool) -> list:
    """Each card as a `ChatCard` model. One that no longer fits is kept as stored (the page, so the
    chat draws what it can) or left out (the model's history), with one warning per message."""
    readable: list = []
    unreadable = False
    for card in cards:
        try:
            readable.append(_CARD.validate_python(card))
        except ValidationError:
            unreadable = True
            if keep_unreadable and isinstance(card, dict):
                readable.append(_without_token(card))
    if unreadable:
        log.warning("unreadable_card", message_id=str(row.id))
    return readable


def _uuids(ids: Iterable[str]) -> list[UUID]:
    return [found for found in map(parse_uuid, ids) if found is not None]


def _ids_of(cards: Iterable[Card], kind: str, key: str, *, target: str | None = None) -> list[str]:
    found = (_part_id(card, kind, key, target=target) for card in cards)
    return [card_id for card_id in found if card_id is not None]


def _is_past(moment: object, now: datetime) -> bool:
    """Whether an approval's expiry has passed. One that can't be read counts as passed: a card
    that can't say when it stops working must not stay open."""
    try:
        return not isinstance(moment, str) or datetime.fromisoformat(moment) <= now
    except (ValueError, TypeError):
        return True


async def _approval_outcomes(
    conn: AsyncConnection, user_id: str, cards: list[Card]
) -> dict[str, dict]:
    ids = _ids_of(cards, "approval", "approval")
    answers = {
        str(row.id): row
        for row in (await repository.approval_answers(conn, user_id, _uuids(ids)) if ids else [])
    }
    now = datetime.now(UTC)
    outcomes: dict[str, dict] = {}
    for card in cards:
        card_id = _part_id(card, "approval", "approval")
        if card_id is None:
            continue
        answer = answers.get(card_id)
        if answer is not None and answer.decision == "declined":
            outcomes[card_id] = {"status": "declined"}
        elif answer is not None:
            outcomes[card_id] = {"status": "approved", "ok": answer.ok, "message": answer.message}
        elif _is_past(card["approval"].get("expiresAt"), now):
            outcomes[card_id] = {"status": "expired"}
    return outcomes


async def _widget_outcomes(
    conn: AsyncConnection, user_id: str, cards: list[Card]
) -> dict[str, dict]:
    ids = _ids_of(cards, "widget_designs", "proposal")
    states = {
        str(row.id): row
        for row in (
            await repository.widget_proposal_states(conn, user_id, _uuids(ids)) if ids else []
        )
    }
    outcomes: dict[str, dict] = {}
    for proposal_id in ids:
        state = states.get(proposal_id)
        if state is None:
            outcomes[proposal_id] = {"status": "gone"}
        elif state.status in ("active", "applied"):
            outcomes[proposal_id] = {"status": "added", "chosen": state.chosen_design or 0}
    return outcomes


async def _schedule_outcomes(
    conn: AsyncConnection, user_id: str, cards: list[Card]
) -> dict[str, dict]:
    """Only a task's schedule card is answered in the chat; a widget's is edited on the widget."""
    ids = _ids_of(cards, "schedule", "proposal", target="task")
    states = {
        str(row.id): row.status
        for row in (await repository.schedule_states(conn, user_id, _uuids(ids)) if ids else [])
    }
    outcomes: dict[str, dict] = {}
    for proposal_id in ids:
        status = states.get(proposal_id)
        if status is None:
            outcomes[proposal_id] = {"status": "gone"}
        elif status == "declined":
            outcomes[proposal_id] = {"status": "declined"}
        elif status != "proposed":
            outcomes[proposal_id] = {"status": "confirmed"}
    return outcomes


async def _with_outcomes(conn: AsyncConnection, user_id: str, cards: list[Card]) -> None:
    """Adds how each card ended, and takes the token off every approval that can no longer be
    answered. A card that is malformed is left as it is."""
    approvals = await _approval_outcomes(conn, user_id, cards)
    widgets = await _widget_outcomes(conn, user_id, cards)
    schedules = await _schedule_outcomes(conn, user_id, cards)
    for card in cards:
        if (card_id := _part_id(card, "approval", "approval")) in approvals:
            card["approval"]["token"] = ""
            card["outcome"] = approvals[card_id]
        elif (card_id := _part_id(card, "widget_designs", "proposal")) in widgets:
            card["outcome"] = widgets[card_id]
        elif (card_id := _part_id(card, "schedule", "proposal")) in schedules:
            card["outcome"] = schedules[card_id]


async def message_page(
    engine: AsyncEngine, user_id: str, agent_id: str, before: int | None, limit: int
) -> MessagePage:
    async with engine.connect() as conn:
        found = await _owned_agent(conn, user_id, agent_id)
        rows = await repository.latest_messages(conn, user_id, found, before, limit + 1)
        newest_first, cursor = keyset_page(rows, limit, lambda row: row.seq)
        page = list(reversed(newest_first))
        cards = [_cards_of(row) for row in page]
        await _with_outcomes(conn, user_id, [card for row_cards in cards for card in row_cards])
    shown = [
        _readable(row, row_cards, keep_unreadable=True)
        for row, row_cards in zip(page, cards, strict=True)
    ]
    messages = [
        MessageView(
            id=row.id,
            role=row.role,
            content=row.content,
            attachments=row.attachments,
            steps=row.steps,
            logins=row.logins,
            cards=row_cards,
            failed=row.failed,
            **({"display": row.display} if row.display is not None else {}),
        )
        for row, row_cards in zip(page, shown, strict=True)
    ]
    return MessagePage(messages=messages, next_cursor=cursor)


async def model_context(engine: AsyncEngine, user_id: str, agent_id: str) -> ModelContext:
    async with engine.connect() as conn:
        found = await _owned_agent(conn, user_id, agent_id)
        rows = await repository.model_messages(conn, user_id, found)
        private = await repository.window_touched_private_data(conn, user_id, found)
    return ModelContext(
        messages=[
            ModelRow(
                role=row.role,
                content=row.content,
                attachments=row.attachments,
                logins=row.logins,
                cards=_readable(row, _cards_of(row), keep_unreadable=False),
                work_log=row.work_log,
                failed=row.failed,
            )
            for row in rows
        ],
        prior_private_data=private,
    )


async def clear_conversation(engine: AsyncEngine, user_id: str, agent_id: str) -> MessagesDeleted:
    async with engine.begin() as conn:
        found = await _owned_agent(conn, user_id, agent_id)
        return MessagesDeleted(deleted=await repository.delete_messages(conn, user_id, found))


async def claim_approval(
    engine: AsyncEngine, user_id: str, agent_id: str, card_id: str, decision: str
) -> None:
    """Takes the one answer a card gets (409 when it already has one). Single use rests on the web
    app opening the sealed token before it claims: that proves the card was issued for this user
    and agent. The id is a random UUID that only the card's owner ever sees, so a claim can't
    be made for a card that was never shown."""
    async with engine.begin() as conn:
        found = await _owned_agent(conn, user_id, agent_id)
        card = parse_uuid(card_id)
        if card is None:
            raise NotFound(MISSING_APPROVAL)
        if not await repository.claim_approval(conn, user_id, found, card, decision):
            raise Conflict(ALREADY_ANSWERED, code="already_answered")


async def record_approval_result(
    engine: AsyncEngine, user_id: str, agent_id: str, card_id: str, ok: bool, message: str
) -> None:
    async with engine.begin() as conn:
        found = await _owned_agent(conn, user_id, agent_id)
        card = parse_uuid(card_id)
        if card is None or not await repository.set_approval_result(
            conn, user_id, found, card, ok, message
        ):
            raise NotFound(MISSING_APPROVAL)
