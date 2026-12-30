import { get } from "./http";

export function getUsers() {
  return get("/users");
}
