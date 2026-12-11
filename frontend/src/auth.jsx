import { createContext, useContext, useEffect, useState, useCallback } from "react";
import { api, setToken, hasToken } from "./api";

const Ctx = createContext(null);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(!hasToken());

  useEffect(() => {
    if (hasToken()) api("/auth/me").then(setUser).catch(() => setToken(null)).finally(() => setReady(true));
    const out = () => setUser(null);
    window.addEventListener("aasef-logout", out);
    return () => window.removeEventListener("aasef-logout", out);
  }, []);

  const login = useCallback(async (email, password) => {
    const r = await api("/auth/login", { method: "POST", form: { username: email, password } });
    setToken(r.access_token);
    setUser(r.user);
  }, []);
  const logout = useCallback(() => { setToken(null); setUser(null); }, []);
  const canEdit = user && (user.role === "admin" || user.role === "engineer");

  return <Ctx.Provider value={{ user, ready, login, logout, canEdit }}>{children}</Ctx.Provider>;
}
