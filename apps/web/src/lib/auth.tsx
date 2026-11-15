"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, refreshSession, setAccessToken, type TokenResponse, type User } from "./api";

interface AuthState {
  user: User | null;
  ready: boolean; // la session initiale a été vérifiée
  login: (email: string, password: string) => Promise<void>;
  register: (data: { email: string; password: string; full_name: string; organization?: string }) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (u: User) => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    refreshSession().then((data) => {
      setUser(data?.user ?? null);
      setReady(true);
    });
  }, []);

  // Renouvelle le jeton d'accès avant son expiration tant que l'onglet est ouvert
  useEffect(() => {
    if (!user) return;
    const id = setInterval(() => {
      refreshSession().then((data) => setUser(data?.user ?? null));
    }, 12 * 60 * 1000);
    return () => clearInterval(id);
  }, [user]);

  const accept = useCallback((data: TokenResponse) => {
    setAccessToken(data.access_token);
    setUser(data.user);
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      accept(await api<TokenResponse>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }));
    },
    [accept],
  );

  const register = useCallback(
    async (data: { email: string; password: string; full_name: string; organization?: string }) => {
      accept(await api<TokenResponse>("/auth/register", { method: "POST", body: JSON.stringify(data) }));
    },
    [accept],
  );

  const logout = useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } finally {
      setAccessToken(null);
      setUser(null);
    }
  }, []);

  return (
    <AuthContext.Provider value={{ user, ready, login, register, logout, setUser }}>{children}</AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth doit être utilisé dans <AuthProvider>");
  return ctx;
}
