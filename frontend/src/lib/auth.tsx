"use client";

/** Auth context: AuthProvider loads the user from the stored token; useAuth gives login, register and logout. */

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { api, isApiError } from "./api";
import { getToken, onUnauthorized, setToken } from "./token";
import type { RegisterInput, Role, User } from "./types";

type Status = "loading" | "authenticated" | "anonymous";

interface AuthContextValue {
  user: User | null;
  status: Status;
  login: (email: string, password: string) => Promise<User>;
  register: (input: RegisterInput) => Promise<User>;
  logout: () => void;
  isStaff: boolean;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = React.useState<User | null>(null);
  const [status, setStatus] = React.useState<Status>("loading");
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const pathRef = React.useRef(pathname);
  pathRef.current = pathname;

  React.useEffect(() => {
    let cancelled = false;
    if (!getToken()) {
      setStatus("anonymous");
      return;
    }
    api.auth
      .me()
      .then((u) => {
        if (cancelled) return;
        setUser(u);
        setStatus("authenticated");
      })
      .catch((err) => {
        if (cancelled) return;
        if (isApiError(err, 401)) setToken(null);
        setUser(null);
        setStatus("anonymous");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  React.useEffect(() => {
    onUnauthorized(() => {
      setUser(null);
      setStatus("anonymous");
      queryClient.clear();
      const here = pathRef.current;
      if (here && !["/", "/login", "/register"].includes(here)) {
        router.replace(`/login?next=${encodeURIComponent(here)}`);
      }
    });
    return () => onUnauthorized(null);
  }, [router, queryClient]);

  const login = React.useCallback(async (email: string, password: string) => {
    const res = await api.auth.login(email, password);
    setToken(res.token);
    setUser(res.user);
    setStatus("authenticated");
    return res.user;
  }, []);

  const register = React.useCallback(async (input: RegisterInput) => {
    const res = await api.auth.register(input);
    setToken(res.token);
    setUser(res.user);
    setStatus("authenticated");
    return res.user;
  }, []);

  const logout = React.useCallback(() => {
    setToken(null);
    setUser(null);
    setStatus("anonymous");
    queryClient.clear();
    router.replace("/login");
  }, [router, queryClient]);

  const value = React.useMemo<AuthContextValue>(
    () => ({ user, status, login, register, logout, isStaff: user?.role === "faculty" || user?.role === "admin" }),
    [user, status, login, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = React.useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

export function homeFor(role: Role | undefined): string {
  return role === "faculty" ? "/faculty" : "/dashboard";
}

/** Only allow same-origin relative redirects from ?next=. */
export function safeNext(next: string | null): string | null {
  if (!next || !next.startsWith("/") || next.startsWith("//")) return null;
  // Browsers treat "\\" like "/" and strip control characters, so "/\\evil.com" would leave the site.
  if (/[\\\u0000-\u001f\u007f]/.test(next)) return null;
  if (typeof window !== "undefined") {
    try {
      const url = new URL(next, window.location.origin);
      // Dot segments can normalise to "//host" (e.g. "/a/..//evil.com"), which is protocol-relative.
      if (url.origin !== window.location.origin || url.pathname.startsWith("//")) return null;
      return url.pathname + url.search + url.hash;
    } catch {
      return null;
    }
  }
  return next;
}
