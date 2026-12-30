export function getApiBaseUrl() {
  return (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
}

export function getStoredToken() {
  return localStorage.getItem("studycircle_token");
}

export function setStoredToken(token) {
  localStorage.setItem("studycircle_token", token);
}

export function clearStoredToken() {
  localStorage.removeItem("studycircle_token");
}

export function getToken() {
  return getStoredToken();
}

export function setToken(token) {
  setStoredToken(token);
}

export function clearToken() {
  clearStoredToken();
}

export class ApiError extends Error {
  constructor(message, { status = 0, data = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

let unauthorizedHandler = null;

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

function buildUrl(path) {
  if (/^https?:\/\//.test(path)) return path;
  const base = getApiBaseUrl();
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${base}${normalizedPath}`;
}

function extractErrorMessage(data, response) {
  if (data && typeof data === "object") {
    if (typeof data.detail === "string" && data.detail.trim()) return data.detail;
    if (Array.isArray(data.detail) && data.detail.length > 0) {
      const first = data.detail[0];
      if (typeof first === "string") return first;
      if (first && typeof first.msg === "string") return first.msg;
    }
    if (typeof data.message === "string" && data.message.trim()) return data.message;
  }
  if (typeof data === "string" && data.trim()) return data;
  return response.statusText || "Request failed";
}

async function parseResponseBody(response) {
  if (response.status === 204) return null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    try {
      return await response.json();
    } catch {
      return null;
    }
  }
  try {
    const text = await response.text();
    return text || null;
  } catch {
    return null;
  }
}

export async function apiRequest(path, options = {}) {
  const {
    method = "GET",
    body,
    headers = {},
    auth = true,
    skipUnauthorizedHandler = false,
  } = options;

  const finalHeaders = new Headers(headers);
  let requestBody;

  if (body !== undefined) {
    if (body instanceof FormData) {
      requestBody = body;
    } else {
      finalHeaders.set("Content-Type", "application/json");
      requestBody = JSON.stringify(body);
    }
  }

  if (auth) {
    const token = getStoredToken();
    if (token) {
      finalHeaders.set("Authorization", `Bearer ${token}`);
    }
  }

  let response;
  try {
    response = await fetch(buildUrl(path), {
      method,
      headers: finalHeaders,
      body: requestBody,
    });
  } catch {
    throw new ApiError("Unable to reach the server. Check your connection and try again.");
  }

  const data = await parseResponseBody(response);

  if (!response.ok) {
    const isAuthValidationFailure =
      response.status === 401 &&
      auth &&
      !skipUnauthorizedHandler &&
      Boolean(getStoredToken());

    if (isAuthValidationFailure && unauthorizedHandler) {
      unauthorizedHandler();
    }

    throw new ApiError(extractErrorMessage(data, response), {
      status: response.status,
      data,
    });
  }

  return data;
}

export function get(path, options) {
  return apiRequest(path, { ...options, method: "GET" });
}

export function post(path, body, options) {
  return apiRequest(path, { ...options, method: "POST", body });
}

export function del(path, options) {
  return apiRequest(path, { ...options, method: "DELETE" });
}
