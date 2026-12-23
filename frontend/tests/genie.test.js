import test from "node:test";
import assert from "node:assert/strict";

import {
  consumeSSE,
  createChatRequest,
  isPreviewExpired,
  isPreviewStale,
  isAffirmative,
} from "../src/api/genie.js";

function createStream(chunks) {
  const encoder = new TextEncoder();

  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(
          typeof chunk === "string"
            ? encoder.encode(chunk)
            : chunk
        );
      }

      controller.close();
    },
  });
}

test(
  "SSE parser handles fragmented events",
  async () => {
    const stream = createStream([
      "event: tool_",
      'call\ndata: {"name":"view_cart"}\n\n',
      "event: final\n",
      'data: {"reply":"Done"}\n\n',
    ]);

    const events = [];

    await consumeSSE(
      stream,
      (event, data) => {
        events.push({ event, data });
      }
    );

    assert.equal(events.length, 2);

    assert.equal(
      events[0].event,
      "tool_call"
    );

    assert.equal(
      events[0].data.name,
      "view_cart"
    );

    assert.equal(
      events[1].data.reply,
      "Done"
    );
  }
);

test(
  "SSE parser ignores heartbeat comments",
  async () => {
    const stream = createStream([
      ": heartbeat\n\n",
      'event: final\ndata: {"reply":"Hello"}\n\n',
    ]);

    const events = [];

    await consumeSSE(
      stream,
      (event) => {
        events.push(event);
      }
    );

    assert.deepEqual(
      events,
      ["final"]
    );
  }
);

test(
  "SSE parser handles split UTF-8 characters",
  async () => {
    const bytes = new TextEncoder().encode(
      'event: final\ndata: {"reply":"₹300"}\n\n'
    );

    const chunks = Array.from(
      bytes,
      (byte) => Uint8Array.of(byte)
    );

    let result;

    await consumeSSE(
      createStream(chunks),
      (_, data) => {
        result = data;
      }
    );

    assert.equal(result.reply, "₹300");
  }
);

test(
  "Interrupted stream is not treated as success",
  async () => {
    const stream = createStream([
      'event: tool_call\ndata: {"name":"place_order"}\n\n',
    ]);

    await assert.rejects(
      consumeSSE(stream, () => {}),
      /before Genie returned/
    );
  }
);

test(
  "Server error event is propagated",
  async () => {
    const stream = createStream([
      'event: error\ndata: {"message":"Turn failed"}\n\n',
    ]);

    await assert.rejects(
      consumeSSE(stream, (event, data) => {
        if (event === "error") {
          throw new Error(data.message);
        }
      }),
      /Turn failed/
    );
  }
);

test(
  "Approval references bind to affirmative messages",
  () => {
    const pending = {
      approval_ref: "current-approval-ref",
    };

    const request = createChatRequest(
      "YES!",
      pending
    );

    assert.equal(
      request.approval_ref,
      pending.approval_ref
    );
  }
);

test(
  "Normal conversational edits do not carry approvals",
  () => {
    const request = createChatRequest(
      "Make it two",
      {
        approval_ref: "old-approval-ref",
      }
    );

    assert.equal(
      request.approval_ref,
      undefined
    );
  }
);

test(
  "Each new turn receives a unique request ID",
  () => {
    const first = createChatRequest("Hello");
    const second = createChatRequest("Hello");

    assert.notEqual(
      first.request_id,
      second.request_id
    );
  }
);

test(
  "Expired preview is detected",
  () => {
    const pending = {
      preview: {
        expires_at: new Date(
          Date.now() - 1000
        ).toISOString(),
      },
    };

    assert.equal(
      isPreviewExpired(pending),
      true
    );
  }
);

test(
  "Changed cart version invalidates preview",
  () => {
    const pending = {
      preview: {
        cart_version: 4,
      },
    };

    const cart = {
      cart_version: 5,
    };

    assert.equal(
      isPreviewStale(pending, cart),
      true
    );
  }
);

test(
  "Affirmative message normalization",
  () => {
    assert.equal(isAffirmative("YES!"), true);
    assert.equal(isAffirmative("haan"), true);

    assert.equal(
      isAffirmative("make it two"),
      false
    );
  }
);