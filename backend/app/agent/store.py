import hashlib

from contextlib import asynccontextmanager

import psycopg

from psycopg.types.json import Jsonb

from starlette.concurrency import run_in_threadpool

from app.db.database import engine

from app.errors import CommerceError

from app.agent.client import open_commerce

from app.agent.graph import (
    fresh_memory,
    public_pending,
    run_graph,
)

from app.agent.provider import plan_intent


@asynccontextmanager
async def connection():

    dsn = engine.url.set(drivername="postgresql").render_as_string(hide_password=False)

    conn = await run_in_threadpool(
        psycopg.connect,
        dsn,
        autocommit=True,
        connect_timeout=5,
    )

    try:
        yield conn

    finally:
        await run_in_threadpool(conn.close)


def load_memory(conn, uid):

    row = conn.execute(
        """
        SELECT state
        FROM agent_conversations
        WHERE user_id = %s
        """,
        (uid,),
    ).fetchone()

    return row[0] if row else fresh_memory()


async def read_state(uid):

    async with connection() as conn:

        m = await run_in_threadpool(load_memory, conn, uid)
        def current_version():
            return conn.execute("SELECT version FROM profiles WHERE user_id = %s", (uid,)).fetchone()
        row = await run_in_threadpool(current_version)
        if row and m.get("profile_version") != row[0]:
            m = {**m, "suggestions": [], "pending": None}

    return {
        "history": m["history"],
        "suggestions": m["suggestions"],
        "pending": public_pending(m),
        "last_order_id": m["last_order_id"],
    }


def begin(conn, uid, request, digest):

    # Prevent multiple simultaneous agent turns
    # for the same authenticated user.
    locked = conn.execute(
        """
        SELECT pg_try_advisory_lock(
            hashtextextended(%s, 0)
        )
        """,
        ("genie:" + str(uid),),
    ).fetchone()[0]

    if not locked:

        raise CommerceError(
            "TURN_BUSY",
            "Another chat turn is running.",
            409,
        )

    # Detect retries and duplicate request IDs.
    row = conn.execute(
        """
        SELECT input_hash, status, response
        FROM agent_turns
        WHERE user_id = %s
        AND request_id = %s
        """,
        (uid, request.request_id),
    ).fetchone()

    if row:

        if row[0] != digest:

            raise CommerceError(
                "REQUEST_ID_REUSED",
                "Use a new request ID for a new message.",
                409,
            )

        if row[1] == "DONE":

            return None, row[2]

        raise CommerceError(
            "TURN_UNCERTAIN",
            "Previous turn interrupted. Review your cart and orders.",
            409,
        )

    m = load_memory(conn, uid)

    # Durably record that execution has started.
    with conn.transaction():

        conn.execute(
            """
            INSERT INTO agent_turns (
                user_id,
                request_id,
                input_hash,
                status,
                created_at
            )
            VALUES (%s, %s, %s, 'RUNNING', now())
            """,
            (
                uid,
                request.request_id,
                digest,
            ),
        )

        # Clear persisted approval before side effects.
        # The current turn retains its local copy.
        conn.execute(
            """
            INSERT INTO agent_conversations (
                user_id, state, updated_at
            )
            VALUES (%s, %s, now())

            ON CONFLICT(user_id)
            DO UPDATE SET
                state = EXCLUDED.state,
                updated_at = now()
            """,
            (
                uid,
                Jsonb(
                    {
                        **m,
                        "pending": None,
                    }
                ),
            ),
        )

    return m, None


def finish(conn, uid, request, m, response):

    # Save memory and turn completion atomically.
    with conn.transaction():

        conn.execute(
            """
            UPDATE agent_conversations
            SET state = %s,
                updated_at = now()
            WHERE user_id = %s
            """,
            (Jsonb(m), uid),
        )

        conn.execute(
            """
            UPDATE agent_turns
            SET status = 'DONE',
                response = %s
            WHERE user_id = %s
            AND request_id = %s
            """,
            (
                Jsonb(response),
                uid,
                request.request_id,
            ),
        )


async def run_turn(uid, token, request, emit):

    digest = hashlib.sha256(request.model_dump_json().encode()).hexdigest()

    async with connection() as conn:

        m, cached = await run_in_threadpool(
            begin,
            conn,
            uid,
            request,
            digest,
        )

        if cached is not None:

            return cached

        async with open_commerce(token, emit) as client:

            m, response = await run_graph(
                m,
                request,
                client,
                planner=plan_intent,
            )

        await run_in_threadpool(
            finish,
            conn,
            uid,
            request,
            m,
            response,
        )

        return response
