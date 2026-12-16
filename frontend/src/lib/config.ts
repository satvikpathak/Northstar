/** Backend origin; the REST API lives under `${API_URL}/api`. */
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");
export const API_BASE = `${API_URL}/api`;

/** Dev-only fixture mode. Off unless NEXT_PUBLIC_MOCK=1 at build time. */
export const MOCK = process.env.NEXT_PUBLIC_MOCK === "1";

export const MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"] as const;
export const EFFORTS = ["low", "medium", "high", "xhigh", "max"] as const;

export const DEMO_ACCOUNTS = [
  { email: "student@demo.edu", role: "student" },
  { email: "faculty@demo.edu", role: "faculty" },
  { email: "admin@demo.edu", role: "admin" },
] as const;
export const DEMO_PASSWORD = "demo1234";
