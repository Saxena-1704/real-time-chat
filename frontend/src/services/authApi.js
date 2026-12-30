import { post, get } from "./http";

export function registerUser(payload) {
  return post("/auth/register", payload, { auth: false, skipAuthRedirect: true });
}

export function loginUser(payload) {
  return post("/auth/login", payload, { auth: false, skipAuthRedirect: true });
}

export function getCurrentUser() {
  return get("/auth/me");
}
