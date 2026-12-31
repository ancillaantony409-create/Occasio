const API_BASE_URL = "http://localhost:5000";

async function apiRequest(path, options = {}) {
  const { method = "GET", body = null, auth = true } = options;

  const headers = { "Content-Type": "application/json" };
  if (auth) {
    const token = getToken();
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
  }

  let response;
  try {
    response = await fetch(API_BASE_URL + path, {
      method: method,
      headers: headers,
      body: body ? JSON.stringify(body) : null,
    });
  } catch (networkError) {
    throw new Error("Could not reach the server. Is the Flask backend running?");
  }

  let data = {};
  try {
    data = await response.json();
  } catch (parseError) {
    // The response had no JSON body
  }

  if (!response.ok) {
    const error = new Error(data.error || "Something went wrong. Please try again.");
    error.status = response.status;
    throw error;
  }

  return data;
}