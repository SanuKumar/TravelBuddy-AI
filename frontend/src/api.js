const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export async function checkHealth() {
  const response = await fetch(`${API_BASE_URL}/health`, {
    method: "GET",
  });

  if (!response.ok) {
    throw new Error("Backend is unreachable");
  }

  return response.json();
}

export async function generateTravelPlan({ message, threadId }) {
  const response = await fetch(`${API_BASE_URL}/api/travel`, {
    method: "POST",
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
