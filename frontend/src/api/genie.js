import {
  buildApiUrl,
  buildHeaders,
  checkResponse,
} from "./client.js";


// =========================================
// Approval messages
// =========================================

const YES_ANSWERS = new Set([
  "yes",
  "confirm",
  "yes place order",
  "place order",
  "haan",
  "ha",
  "proceed",
]);

const NO_ANSWERS = new Set([
  "no",
  "no thanks",
  "not now",
  "reject",
  "don't order",
  "do not order",
  "nahi",
]);


// =========================================
// Message normalization
// =========================================

export function normalizeMessage(message) {
  return message
    .trim()
    .toLowerCase()
    .replace(/[.!?]+$/, "")
    .trim();
}


export function isAffirmative(message) {
  return YES_ANSWERS.has(
    normalizeMessage(message)
  );
}


// =========================================
// Chat request construction
// =========================================

export function createChatRequest(
  message,
  pending = null
) {
  const normalized = normalizeMessage(message);

  const request = {
    request_id: crypto.randomUUID(),
    message: message.trim(),
  };

  if (
    pending &&
    (
      YES_ANSWERS.has(normalized) ||
      NO_ANSWERS.has(normalized)
    )
  ) {
    request.approval_ref = pending.approval_ref;
  }

  return request;
}


// =========================================
// Confirmation validation
// =========================================

export function isPreviewExpired(pending) {
  const expiresAt = pending?.preview?.expires_at;

  if (!expiresAt) {
    return false;
  }

  return (
    new Date(expiresAt).getTime() <= Date.now()
  );
}


export function isPreviewStale(pending, cart) {
  const version = pending?.preview?.cart_version;

  if (version == null || !cart) {
    return false;
  }

  return version !== cart.cart_version;
}


// =========================================
// Server-Sent Events parser
// =========================================

export async function consumeSSE(
  stream,
  onEvent
) {
  if (!stream) {
    throw new Error(
      "Streaming response is unavailable."
    );
  }

  const reader = stream.getReader();
  const decoder = new TextDecoder();

  let buffer = "";
  let completed = false;

  function processEvent(frame) {
    let eventType = "message";
    const dataLines = [];

    for (const line of frame.split(/\r?\n/)) {
      if (line.startsWith("event:")) {
        eventType = line.slice(6).trim();
      }

      if (line.startsWith("data:")) {
        dataLines.push(
          line.slice(5).replace(/^ /, "")
        );
      }
    }

    // Ignore heartbeat comments.
    if (dataLines.length === 0) {
      return;
    }

    const data = JSON.parse(
      dataLines.join("\n")
    );

    onEvent(eventType, data);

    if (
      eventType === "final" ||
      eventType === "error"
    ) {
      completed = true;
    }
  }

  try {
    while (!completed) {
      const { done, value } =
        await reader.read();

      buffer += decoder.decode(value, {
        stream: !done,
      });

      let separator;

      while (
        !completed &&
        (separator = /\r?\n\r?\n/.exec(buffer))
      ) {
        const frame = buffer.slice(
          0,
          separator.index
        );

        buffer = buffer.slice(
          separator.index +
          separator[0].length
        );

        processEvent(frame);
      }

      if (done) {
        if (!completed && buffer.trim()) {
          processEvent(buffer);
        }

        break;
      }
    }

    if (!completed) {
      throw new Error(
        "The connection ended before Genie returned " +
        "a final response. Review your cart and orders " +
        "before retrying."
      );
    }

  } finally {
    await reader.cancel().catch(() => {});

    reader.releaseLock();
  }
}


// =========================================
// Streaming Genie API
// =========================================

export async function streamGenieChat(
  token,
  request,
  onEvent,
  signal
) {
  const response = await fetch(
    buildApiUrl("/genie/chat/stream"),
    {
      method: "POST",

      headers: {
        ...buildHeaders(token, true),
        Accept: "text/event-stream",
      },

      body: JSON.stringify(request),

      signal,
    }
  );

  await checkResponse(response);

  const contentType =
    response.headers.get("content-type");

  if (
    !contentType?.includes("text/event-stream")
  ) {
    throw new Error(
      "The server did not return an SSE stream."
    );
  }

  await consumeSSE(
    response.body,
    onEvent
  );
}