import axios from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "http://localhost:8000/api",
  timeout: 120000,
});

export async function analyzeTrip(payload) {
  try {
    const { data } = await api.post("/analyze/", payload);
    return data;
  } catch (err) {
    if (err.response?.data?.error) throw new Error(err.response.data.error);
    if (err.code === "ECONNABORTED") throw new Error("The request took too long. Please try again.");
    if (!err.response) throw new Error("Cannot reach the server. Is the backend running on port 8000?");
    throw new Error(`Server error (${err.response.status})`);
  }
}

// Free hosts put idle servers to sleep. Ping on page load so the first search is not slow.
export function warmUp() {
  api.get("/health/", { timeout: 60000 }).catch(() => {});
}

export default api;
