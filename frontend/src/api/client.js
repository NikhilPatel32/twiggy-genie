const API_BASE_URL = (
  import.meta.env?.VITE_API_BASE_URL || ""
).replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message, status, code = null) {
    super(message);

    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export function buildApiUrl(path) {
  return `${API_BASE_URL}/api${path}`;
}

export function buildHeaders(
  token,
  hasBody = false
) {
  const headers = {};

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  if (hasBody) {
    headers["Content-Type"] = "application/json";
  }

  return headers;
}

export async function checkResponse(response) {
  if (response.ok) {
    return response;
  }

  let data = null;

  try {
    data = await response.json();
  } catch {
    // The response might be an HTML gateway error.
  }

  let message =
    data?.error?.message ||
    `Request failed with status ${response.status}`;

  if (typeof data?.detail === "string") {
    message = data.detail;
  } else if (Array.isArray(data?.detail)) {
    message = data.detail
      .map((item) => {
        const field = item.loc?.at(-1);

        return `${field}: ${item.msg}`;
      })
      .join("; ");
  }

  throw new ApiError(
    message,
    response.status,
    data?.error?.code
  );
}

export async function apiRequest(
  path,
  {
    method = "GET",
    token = null,
    body,
    signal,
  } = {}
) {
  const response = await fetch(
    buildApiUrl(path),
    {
      method,
      cache: "no-store",

      headers: buildHeaders(
        token,
        body !== undefined
      ),

      body:
        body === undefined
          ? undefined
          : JSON.stringify(body),

      signal,
    }
  );

  await checkResponse(response);

  if (response.status === 204) {
    return null;
  }

  return response.json();
}