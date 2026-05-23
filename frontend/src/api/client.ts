import axios from "axios";

const api = axios.create({
  baseURL: "http://127.0.0.1:8000", // 🔥 FIXED
  headers: { "Content-Type": "application/json" },
});

// ✅ Attach JWT from localStorage
api.interceptors.request.use((config) => {
  const token = localStorage.getItem("access_token");

  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }

  return config;
});

// ✅ Handle expired token
api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401) {
      localStorage.removeItem("access_token");
      console.warn("Token expired. Please login again.");
      window.location.href = "/login";
    }
    return Promise.reject(err);
  }
);

export default api;