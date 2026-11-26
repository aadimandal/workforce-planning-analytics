"""Durable, session-private chat history and idempotent completed turns."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from sqlite3 import IntegrityError

from fastapi import HTTPException

from .parser import Query


SCHEMA = (
    """CREATE TABLE IF NOT EXISTS chat_conversations(
        id TEXT PRIMARY KEY,
        owner_key TEXT NOT NULL,
        workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
        title TEXT NOT NULL,
        source_key TEXT NOT NULL,
        context_json TEXT NOT NULL,
        state_json TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),
        revision INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE INDEX IF NOT EXISTS chat_conversations_scope
        ON chat_conversations(owner_key, workspace_id, archived, updated_at DESC)""",
    """CREATE TABLE IF NOT EXISTS chat_turns(
        id INTEGER PRIMARY KEY,
        conversation_id TEXT NOT NULL REFERENCES chat_conversations(id) ON DELETE CASCADE,
        owner_key TEXT NOT NULL,
        workspace_key TEXT NOT NULL,
        request_id TEXT,
        input_hash TEXT,
        message TEXT NOT NULL,
        reply_json TEXT NOT NULL,
        UNIQUE(owner_key, workspace_key, request_id)
    )""",
    "CREATE INDEX IF NOT EXISTS chat_turns_conversation ON chat_turns(conversation_id, id)",
)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def owner_key(token):
    return sha256(token.encode()).hexdigest()


def summary(row):
    return {key: bool(row[key]) if key == "archived" else row[key]
            for key in ("id", "title", "updated_at", "archived")}


class ConversationHistory:
    def __init__(self, database):
        self.database = database
        with database.transaction() as conn:
            for statement in SCHEMA:
                conn.execute(statement)

    def list(self, token, workspace, archived, query):
        with self.database.transaction(write=False) as conn:
            rows = conn.execute(
                """SELECT id, title, updated_at, archived FROM chat_conversations c
                   WHERE c.owner_key=? AND c.workspace_id IS ? AND c.archived=?
                   AND (?='' OR instr(lower(c.title), lower(?)) > 0 OR EXISTS (
                       SELECT 1 FROM chat_turns t WHERE t.conversation_id=c.id
                       AND (instr(lower(t.message), lower(?)) > 0 OR instr(lower(t.reply_json), lower(?)) > 0)))
                   ORDER BY c.updated_at DESC, c.id DESC LIMIT 100""",
                (owner_key(token), workspace, int(archived), query, query, query, query),
            ).fetchall()
        return [summary(row) for row in rows]

    @staticmethod
    def owned(conn, token, workspace, identifier):
        row = conn.execute(
            "SELECT * FROM chat_conversations WHERE id=? AND owner_key=? AND workspace_id IS ?",
            (identifier, owner_key(token), workspace),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Conversation unavailable.")
        return row

    def state(self, token, workspace, identifier):
        with self.database.transaction(write=False) as conn:
            row = self.owned(conn, token, workspace, identifier)
            state = json.loads(row["state_json"])
        if row["archived"]:
            raise HTTPException(409, "Restore this conversation before continuing it.")
        if state.get("previous"):
            state["previous"] = Query(**state["previous"])
        return state, row["source_key"], row["revision"]

    def detail(self, token, workspace, identifier):
        with self.database.transaction(write=False) as conn:
            row = self.owned(conn, token, workspace, identifier)
            turns = conn.execute(
                "SELECT message, reply_json FROM chat_turns WHERE conversation_id=? ORDER BY id",
                (identifier,),
            ).fetchall()
        messages = []
        for turn in turns:
            reply = json.loads(turn["reply_json"])
            messages.extend(({"role": "user", "text": turn["message"]},
                             {"role": "assistant", "text": reply["reply"], "reply": reply}))
        detail = {**summary(row), "context": json.loads(row["context_json"]), "messages": messages}
        if ledger := json.loads(row["state_json"]).get("budget_requirement_ledger"):
            detail["requirement_ledger"] = ledger
        return detail

    @staticmethod
    def current_budget_ledger(conversation, formulation_id):
        state = json.loads(conversation["state_json"])
        ledger = state.get("budget_requirement_ledger")
        if conversation["archived"] or (ledger and ledger["active_formulation_id"] != formulation_id):
            raise HTTPException(409, "This wage review is no longer current. Use the latest review from the conversation.")
        return state, ledger

    def budget_formulation(self, token, workspace, reference):
        with self.database.transaction(write=False) as conn:
            conversation = self.owned(conn, token, workspace, reference.conversation_id)
            row = conn.execute(
                """SELECT json_extract(reply_json, '$.action.formulation') AS formulation
                   FROM chat_turns WHERE conversation_id=?
                   AND json_extract(reply_json, '$.action.formulation.id')=?""",
                (reference.conversation_id, reference.formulation_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "Budget formulation unavailable.")
            _, ledger = self.current_budget_ledger(conversation, reference.formulation_id)
        trace = ledger["trace"] if ledger else json.loads(row["formulation"])
        return {**trace, "conversation_id": reference.conversation_id}

    def guided_forecast_review(self, token, workspace, source_id, reference):
        with self.database.transaction(write=False) as conn:
            conversation = self.owned(conn, token, workspace, reference.conversation_id)
            if conversation["archived"]:
                raise HTTPException(409, "Restore this conversation before continuing its forecast review.")
            if json.loads(conversation["context_json"]).get("planning_input_id") != source_id:
                raise HTTPException(409, "The forecast review refers to a different approved input.")
            turn = conn.execute(
                """SELECT message, reply_json FROM chat_turns WHERE conversation_id=?
                   AND json_extract(reply_json, '$.guided_start.conversation_ref.review_id')=?""",
                (reference.conversation_id, reference.review_id),
            ).fetchone()
            if turn is None:
                raise HTTPException(404, "Guided forecast review unavailable.")
            reply = json.loads(turn["reply_json"])
            current = json.loads(conversation["state_json"]).get("material_reviews", {}).get("demand_forecast")
            review = reply["material_integrity"]
            if review != current:
                raise HTTPException(409, "The forecast scope changed. Open the latest guided review.")
        return turn["message"], review["requirements"]

    def require_current_budget(self, token, workspace, trace):
        with self.database.transaction(write=False) as conn:
            conversation = self.owned(conn, token, workspace, trace["conversation_id"])
            _, ledger = self.current_budget_ledger(conversation, trace["id"])
            if ledger and ledger["status"] == "confirmed" and (
                ledger["trace"]["confirmed_form_values"] != trace["confirmed_form_values"]
            ):
                raise HTTPException(409, "The wage review already confirmed a different scope. Use the confirmed review.")

    def confirm_current_budget(self, token, workspace, trace):
        """Record approval of the requirements in the same transaction as run publication."""
        with self.database.transaction() as conn:
            conversation = self.owned(conn, token, workspace, trace["conversation_id"])
            state, ledger = self.current_budget_ledger(conversation, trace["id"])
            if not ledger or ledger["status"] == "confirmed":
                return
            state["budget_requirement_ledger"] = {**ledger, "status": "confirmed", "trace": trace}
            conn.execute("UPDATE chat_conversations SET state_json=?, revision=revision+1 WHERE id=?",
                         (encoded(state), trace["conversation_id"]))

    def update(self, token, workspace, identifier, title, archived):
        with self.database.transaction() as conn:
            row = self.owned(conn, token, workspace, identifier)
            conn.execute(
                "UPDATE chat_conversations SET title=?, archived=? WHERE id=?",
                (title if title is not None else row["title"],
                 int(archived) if archived is not None else row["archived"], identifier),
            )
            return summary(self.owned(conn, token, workspace, identifier))

    def delete(self, token, workspace, identifier):
        with self.database.transaction() as conn:
            self.owned(conn, token, workspace, identifier)
            conn.execute("DELETE FROM chat_conversations WHERE id=?", (identifier,))

    def replay(self, token, workspace, request_id, input_hash):
        if request_id is None:
            return None
        with self.database.transaction(write=False) as conn:
            turn = conn.execute(
                """SELECT input_hash, reply_json FROM chat_turns
                   WHERE owner_key=? AND workspace_key=? AND request_id=?""",
                (owner_key(token), workspace or "", request_id),
            ).fetchone()
        if turn is None:
            return None
        if turn["input_hash"] != input_hash:
            raise HTTPException(409, "This request identifier already belongs to a different message or scope.")
        return json.loads(turn["reply_json"])

    def append(self, token, workspace, identifier, source_key, context, expected, state, message, reply,
               request_id, input_hash):
        previous = state.get("previous")
        stored_state = encoded({**state, "previous": previous.as_dict() if previous else None})
        now = datetime.now(timezone.utc).isoformat()
        try:
            with self.database.transaction() as conn:
                if expected is None:
                    title = " ".join(message.split())
                    conn.execute(
                        """INSERT INTO chat_conversations
                           (id, owner_key, workspace_id, title, source_key, context_json, state_json, updated_at)
                           VALUES (?,?,?,?,?,?,?,?)""",
                        (identifier, owner_key(token), workspace, title[:77] + "…" if len(title) > 80 else title,
                         source_key, encoded(context), stored_state, now),
                    )
                else:
                    self.owned(conn, token, workspace, identifier)
                    changed = conn.execute(
                        """UPDATE chat_conversations SET state_json=?, updated_at=?, revision=revision+1
                           WHERE id=? AND revision=? AND archived=0""",
                        (stored_state, now, identifier, expected),
                    ).rowcount
                    if not changed:
                        raise HTTPException(409, "The conversation changed. Reload it before trying again.")
                conn.execute(
                    """INSERT INTO chat_turns
                       (conversation_id, owner_key, workspace_key, request_id, input_hash, message, reply_json)
                       VALUES (?,?,?,?,?,?,?)""",
                    (identifier, owner_key(token), workspace or "", request_id, input_hash, message, encoded(reply)),
                )
        except IntegrityError as error:
            replay = self.replay(token, workspace, request_id, input_hash)
            if replay is not None:
                return replay
            raise HTTPException(409, "The workspace or conversation changed during calculation.") from error
        return reply
