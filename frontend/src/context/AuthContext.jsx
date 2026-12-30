import { useCallback, useEffect, useMemo, useState } from "react";
import { AuthContext } from "./auth-context";
import { getCurrentUser, loginUser, registerUser } from "../services/authApi";
import { clearToken, getToken, setToken, setUnauthorizedHandler } from "../services/http";

function getErrorMessage(error, fallback) {
  if (error && typeof error.message === "string" && error.message.trim()) {
    return error.message;
  }
  return fallback;
}

export function AuthProvider({ children }) {
  const [token, setTokenState] = useState(() => getToken());
  const [user, setUser] = useState(null);
  const [isBootstrapping, setIsBootstrapping] = useState(() => Boolean(getToken()));
  const [authNotice, setAuthNotice] = useState(null);

  const clearSession = useCallback((notice = null) => {
    clearToken();
    setTokenState(null);
    setUser(null);
    setAuthNotice(notice);
    setIsBootstrapping(false);
  }, []);

  const completeAuthentication = useCallback(async (accessToken) => {
    setToken(accessToken);
    setTokenState(accessToken);
    try {
      const me = await getCurrentUser();
      setUser(me);
      setAuthNotice(null);
      return me;
    } catch (error) {
      clearToken();
      setTokenState(null);
      setUser(null);
      throw error;
    } finally {
      setIsBootstrapping(false);
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      clearSession("Your session expired. Please sign in again.");
    });
    return () => setUnauthorizedHandler(null);
  }, [clearSession]);

  useEffect(() => {
    let active = true;
    const existingToken = getToken();

    if (!existingToken) {
      return () => {
        active = false;
      };
    }

    getCurrentUser()
      .then((me) => {
        if (!active) return;
        setUser(me);
        setTokenState(existingToken);
      })
      .catch((error) => {
        if (!active) return;
        if (error?.status === 401) {
          clearSession("Your session expired. Please sign in again.");
        } else {
          clearSession(getErrorMessage(error, "We couldn't restore your session. Please sign in again."));
        }
      })
      .finally(() => {
        if (active) setIsBootstrapping(false);
      });

    return () => {
      active = false;
    };
  }, [clearSession]);

  const login = useCallback(
    async (credentials) => {
      const result = await loginUser(credentials);
      await completeAuthentication(result.access_token);
    },
    [completeAuthentication],
  );

  const register = useCallback(
    async (payload) => {
      await registerUser(payload);
      const result = await loginUser({ email: payload.email, password: payload.password });
      await completeAuthentication(result.access_token);
    },
    [completeAuthentication],
  );

  const logout = useCallback(
    (notice = null) => {
      clearSession(notice);
    },
    [clearSession],
  );

  const clearAuthNotice = useCallback(() => setAuthNotice(null), []);

  const value = useMemo(
    () => ({
      token,
      user,
      isAuthenticated: Boolean(token && user),
      isBootstrapping,
      authNotice,
      login,
      register,
      logout,
      clearAuthNotice,
    }),
    [token, user, isBootstrapping, authNotice, login, register, logout, clearAuthNotice],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
