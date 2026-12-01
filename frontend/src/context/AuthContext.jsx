import {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import AuthContext from "./auth-context";

import {
  getCurrentUser,
  exchangeOAuthCode,
  loginUser,
  logoutUser,
  registerUser,
} from "../services/authService";
import {
  SESSION_CLEARED_EVENT,
  SESSION_REFRESHED_EVENT,
} from "../api/httpClient";

const STORAGE_KEYS = {
  accessToken: "vextro_access_token",
  refreshToken: "vextro_refresh_token",
  user: "vextro_user",
};

function readStoredUser() {
  const storedUser = localStorage.getItem(STORAGE_KEYS.user);

  if (!storedUser) {
    return null;
  }

  try {
    return JSON.parse(storedUser);
  } catch {
    localStorage.removeItem(STORAGE_KEYS.user);
    return null;
  }
}

function storeSession(session) {
  localStorage.setItem(
    STORAGE_KEYS.accessToken,
    session.access_token,
  );

  localStorage.setItem(
    STORAGE_KEYS.refreshToken,
    session.refresh_token,
  );

  localStorage.setItem(
    STORAGE_KEYS.user,
    JSON.stringify(session.user),
  );
}

function clearStoredSession() {
  localStorage.removeItem(STORAGE_KEYS.accessToken);
  localStorage.removeItem(STORAGE_KEYS.refreshToken);
  localStorage.removeItem(STORAGE_KEYS.user);
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(readStoredUser);
  const [isInitializing, setIsInitializing] = useState(true);

  const clearSession = useCallback(() => {
    clearStoredSession();
    setUser(null);
  }, []);

  useEffect(() => {
    let isMounted = true;

    async function restoreSession() {
      const accessToken = localStorage.getItem(
        STORAGE_KEYS.accessToken,
      );

      if (!accessToken) {
        if (isMounted) {
          setIsInitializing(false);
        }

        return;
      }

      try {
        const currentUser = await getCurrentUser();

        if (!isMounted) {
          return;
        }

        localStorage.setItem(
          STORAGE_KEYS.user,
          JSON.stringify(currentUser),
        );

        setUser(currentUser);
      } catch {
        if (isMounted) {
          clearSession();
        }
      } finally {
        if (isMounted) {
          setIsInitializing(false);
        }
      }
    }

    restoreSession();

    return () => {
      isMounted = false;
    };
  }, [clearSession]);

  useEffect(() => {
    function handleSessionCleared() {
      setUser(null);
    }

    function handleSessionRefreshed(event) {
      if (event.detail) {
        setUser(event.detail);
      }
    }

    window.addEventListener(
      SESSION_CLEARED_EVENT,
      handleSessionCleared,
    );
    window.addEventListener(
      SESSION_REFRESHED_EVENT,
      handleSessionRefreshed,
    );

    return () => {
      window.removeEventListener(
        SESSION_CLEARED_EVENT,
        handleSessionCleared,
      );
      window.removeEventListener(
        SESSION_REFRESHED_EVENT,
        handleSessionRefreshed,
      );
    };
  }, []);

  const login = useCallback(async (credentials) => {
    const session = await loginUser(credentials);

    storeSession(session);
    setUser(session.user);

    return session.user;
  }, []);

  const register = useCallback(async (payload) => {
    return registerUser(payload);
  }, []);

  const completeOAuthLogin = useCallback(async (code) => {
    const session = await exchangeOAuthCode(code);
    storeSession(session);
    setUser(session.user);
    return session.user;
  }, []);

  // Show profile changes made by the signed-in user.
  const updateUser = useCallback((nextUser) => {
    localStorage.setItem(STORAGE_KEYS.user, JSON.stringify(nextUser));
    setUser(nextUser);
  }, []);

  // Changing the password revokes the stored tokens, so keep the new ones.
  const replaceSession = useCallback((session) => {
    storeSession(session);
    setUser(session.user);
  }, []);

  const logout = useCallback(async () => {
    const refreshToken = localStorage.getItem(
      STORAGE_KEYS.refreshToken,
    );

    try {
      if (refreshToken) {
        await logoutUser(refreshToken);
      }
    } finally {
      clearSession();
    }
  }, [clearSession]);

  const hasRole = useCallback(
    (...allowedRoles) => {
      if (!user?.roles || allowedRoles.length === 0) {
        return false;
      }

      const normalizedUserRoles = user.roles.map((role) =>
        role.toLowerCase(),
      );

      return allowedRoles.some((role) =>
        normalizedUserRoles.includes(role.toLowerCase()),
      );
    },
    [user],
  );

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      isInitializing,
      login,
      register,
      completeOAuthLogin,
      updateUser,
      replaceSession,
      logout,
      hasRole,
    }),
    [
      user,
      isInitializing,
      login,
      register,
      completeOAuthLogin,
      updateUser,
      replaceSession,
      logout,
      hasRole,
    ],
  );

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
}
