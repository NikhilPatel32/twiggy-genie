import {
  useState,
  useCallback,
  useMemo,
} from "react";

import { AuthContext } from "./authContext.js";

const TOKEN_KEY = "twiggy.session.v1";

export default function AuthProvider({
  children,
}) {
  const [token, setToken] = useState(() => {
    return sessionStorage.getItem(TOKEN_KEY);
  });

  const login = useCallback((newToken) => {
    sessionStorage.setItem(
      TOKEN_KEY,
      newToken
    );

    setToken(newToken);
  }, []);

  const logout = useCallback(() => {
    sessionStorage.removeItem(TOKEN_KEY);

    setToken(null);
  }, []);

  const value = useMemo(
    () => ({
      token,
      login,
      logout,
      isAuthenticated: Boolean(token),
    }),
    [token, login, logout]
  );

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
}