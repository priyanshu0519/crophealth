"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiRequest, setCsrfToken } from "@/lib/api";
import type { AuthSessionResponse, UserPublic } from "@/types/api";

interface AuthContextValue {
  user: UserPublic | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<UserPublic>;
  register: (payload: {
    email: string;
    full_name: string;
    organization?: string;
    password: string;
  }) => Promise<UserPublic>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  hasPermission: (perm: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserPublic | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    try {
      const data = await apiRequest<AuthSessionResponse>("/auth/me");
      setCsrfToken(data.csrf_token);
      setUser(data.user);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  const login = async (email: string, password: string): Promise<UserPublic> => {
    const data = await apiRequest<AuthSessionResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setCsrfToken(data.csrf_token);
    setUser(data.user);
    return data.user;
  };

  const register = async (payload: {
    email: string;
    full_name: string;
    organization?: string;
    password: string;
  }): Promise<UserPublic> => {
    const data = await apiRequest<AuthSessionResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setCsrfToken(data.csrf_token);
    setUser(data.user);
    return data.user;
  };

  const logout = async () => {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
    } finally {
      setCsrfToken(null);
      setUser(null);
    }
  };

  const hasPermission = useCallback(
    (perm: string) => {
      if (!user) return false;
      return user.role_name === "admin" || user.permissions.includes(perm);
    },
    [user]
  );

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser, hasPermission }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }
  return ctx;
}
