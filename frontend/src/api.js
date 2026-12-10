const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export async function checkHealth() {
  const response = await fetch(`${API_BASE_URL}/health`, {
    method: "GET",
    credentials: "include",
  });

  if (!response.ok) {
    throw new Error("Backend is unreachable");
  }

  return response.json();
}

export async function checkReadiness() {
  const response = await fetch(`${API_BASE_URL}/health/ready`, {
    method: "GET",
    credentials: "include",
  });
  let data = null;
  try {
    data = await response.json();
  } catch {
    // ignore non-JSON
  }
  return {
    ok: response.ok,
    status: data?.status || (response.ok ? "ready" : "degraded"),
    dependencies: data?.dependencies || null,
  };
}

export async function fetchCurrentUser() {
  const response = await fetch(`${API_BASE_URL}/api/auth/me`, {
    method: "GET",
    credentials: "include",
  });
  if (!response.ok) {
    return { authenticated: false, owner_id: null, user: null };
  }
  return response.json();
}

export async function registerUser({ name, email, password }) {
  const response = await fetch(`${API_BASE_URL}/api/auth/register`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, email, password }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.success) {
    throw new Error(data.error || data.detail || "Registration failed.");
  }
  return data;
}

export async function loginUser({ email, password }) {
  const response = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.success) {
    throw new Error(data.error || data.detail || "Invalid email or password.");
  }
  return data;
}

export async function logoutUser() {
  const response = await fetch(`${API_BASE_URL}/api/auth/logout`, {
    method: "POST",
    credentials: "include",
  });
  if (!response.ok) {
    throw new Error("Could not sign out.");
  }
  return response.json();
}

export async function updateUserProfile({
  name,
  email,
  currentPassword,
  newPassword,
}) {
  const body = { name, email };
  if (newPassword) {
    body.current_password = currentPassword;
    body.new_password = newPassword;
  }

  const response = await fetch(`${API_BASE_URL}/api/auth/me`, {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.success) {
    throw new Error(data.error || data.detail || "Could not update profile.");
  }
  return data;
}

export async function generateTravelPlan({ message, threadId }) {
  const response = await fetch(`${API_BASE_URL}/api/travel`, {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      message,
      thread_id: threadId || null,
    }),
  });

  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error("Received an invalid response from the server.");
  }

  if (!response.ok || !data.success) {
    throw new Error(data.error || "Something went wrong while generating your travel plan.");
  }

  return data;
}

export async function streamTravelPlan({ message, threadId, onEvent, signal }) {
  const response = await fetch(`${API_BASE_URL}/api/travel/stream`, {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify({
      message,
      thread_id: threadId || null,
    }),
    signal,
  });

  if (!response.ok) {
    let errorMessage = `Request failed (${response.status})`;
    try {
      const errData = await response.json();
      if (errData?.error) {
        errorMessage = errData.error;
      }
    } catch {
      // Ignore non-JSON error body
    }
    throw new Error(errorMessage);
  }

  if (!response.body) {
    throw new Error("Streaming is not supported in this browser.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let finalData = null;

  const processBlock = (block) => {
    const dataLines = block
      .split("\n")
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).trim());

    if (dataLines.length === 0) {
      return;
    }

    const payload = JSON.parse(dataLines.join("\n"));
    onEvent?.(payload);

    if (payload.type === "error") {
      throw new Error(payload.error || "Stream execution failed.");
    }
    if (payload.type === "complete") {
      finalData = payload.data;
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }

    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      if (block.trim()) {
        processBlock(block);
      }
    }
  }

  if (buffer.trim()) {
    processBlock(buffer);
  }

  if (!finalData) {
    throw new Error("Stream ended before a travel plan was returned.");
  }

  return finalData;
}

export async function fetchTrips(limit = 30) {
  const response = await fetch(`${API_BASE_URL}/api/trips?limit=${limit}`, {
    credentials: "include",
  });
  if (!response.ok) {
    return [];
  }
  const data = await response.json();
  return Array.isArray(data.trips) ? data.trips : [];
}

export async function fetchTripById(threadId) {
  const response = await fetch(
    `${API_BASE_URL}/api/trips/${encodeURIComponent(threadId)}`,
    { credentials: "include" }
  );
  if (!response.ok) {
    throw new Error("Could not load saved trip.");
  }
  const data = await response.json();
  return data.trip;
}

export async function deleteTripById(threadId) {
  const response = await fetch(
    `${API_BASE_URL}/api/trips/${encodeURIComponent(threadId)}`,
    { method: "DELETE", credentials: "include" }
  );
  if (!response.ok) {
    throw new Error("Could not delete trip.");
  }
  return response.json();
}

export async function searchHotels(query, limit = 8) {
  const params = new URLSearchParams({
    q: query,
    limit: String(limit),
  });
  const response = await fetch(`${API_BASE_URL}/api/hotels/search?${params}`, {
    credentials: "include",
  });
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error("Invalid response from hotel search API.");
  }
  if (!response.ok || !data.success) {
    throw new Error(data.error || "Could not search hotels.");
  }
  return Array.isArray(data.hotels) ? data.hotels : [];
}

export async function fetchTripHotels(threadId) {
  const response = await fetch(
    `${API_BASE_URL}/api/trips/${encodeURIComponent(threadId)}/hotels`,
    { credentials: "include" }
  );
  if (!response.ok) {
    return [];
  }
  const data = await response.json();
  return Array.isArray(data.hotels) ? data.hotels : [];
}
