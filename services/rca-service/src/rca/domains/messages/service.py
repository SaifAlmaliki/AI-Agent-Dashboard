"""A conversation with an agent: saving what was said, paging it back with the answers to its
cards, and the history the model gets."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from uuid import UUID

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

ALREADY_ANSWERED = "You've already answered this request."
MISSING_APPROVAL = "This approval no longer exists."
# How long the web app seals an approval for. Only cards saved before they carried `expiresAt`
# fall back to it, counted from their message.
LEGACY_APPROVAL_LIFETIME = timedelta(minutes=30)

Card = dict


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


def _cards_of(row: Row) -> list[Card]:
    """The saved cards, each approval with an expiry (a card saved without one expires
    `LEGACY_APPROVAL_LIFETIME` after its message)."""
    cards = list(row.cards)
    for card in cards:
        approval = card.get("approval") if card.get("kind") == "approval" else None
        if approval is not None and "expiresAt" not in approval:
            approval["expiresAt"] = _iso(row.created_at + LEGACY_APPROVAL_LIFETIME)
    return cards


def _uuids(ids: Iterable[str]) -> list[UUID]:
    return [found for found in map(parse_uuid, ids) if found is not None]


def _ids_of(cards: Iterable[Card], kind: str, key: str, *, target: str | None = None) -> list[str]:
    return [
        card[key]["id"]
        for card in cards
        if card["kind"] == kind and (target is None or card[key]["target"] == target)
    ]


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
        if card["kind"] != "approval":
            continue
        approval = card["approval"]
        answer = answers.get(approval["id"])
        if answer is not None and answer.decision == "declined":
            outcomes[approval["id"]] = {"status": "declined"}
        elif answer is not None:
            outcomes[approval["id"]] = {
                "status": "approved",
                "ok": answer.ok,
                "message": answer.message,
            }
        elif datetime.fromisoformat(approval["expiresAt"]) <= now:
            outcomes[approval["id"]] = {"status": "expired"}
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
    answered."""
    approvals = await _approval_outcomes(conn, user_id, cards)
    widgets = await _widget_outcomes(conn, user_id, cards)
    schedules = await _schedule_outcomes(conn, user_id, cards)
    for card in cards:
        match card["kind"]:
            case "approval" if card["approval"]["id"] in approvals:
                card["approval"]["token"] = ""
                card["outcome"] = approvals[card["approval"]["id"]]
            case "widget_designs" if card["proposal"]["id"] in widgets:
                card["outcome"] = widgets[card["proposal"]["id"]]
            case "schedule" if card["proposal"]["id"] in schedules:
                card["outcome"] = schedules[card["proposal"]["id"]]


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
        for row, row_cards in zip(page, cards, strict=True)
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
                cards=_cards_of(row),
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
