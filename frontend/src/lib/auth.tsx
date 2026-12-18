"use client";

/** Auth context: AuthProvider loads the user from the stored token; useAuth gives login, register and logout. */

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { api, isApiError } from "./api";
import { ReadOnlyContext, setReadOnlySession } from "./read-only";
import { getToken, onUnauthorized, setToken } from "./token";
import type { RegisterInput, Role, User } from "./types";

type Status = "loading" | "authenticated" | "anonymous";

interface AuthContextValue {
  user: User | null;
  status: Status;
  login: (email: string, password: string) => Promise<User>;
  register: (input: RegisterInput) => Promise<User>;
  /** Open (or switch) a public read-only demo session; no password. */
  startDemo: (role: "student" | "faculty") => Promise<User>;
  /** Sign out, then open ``to`` (default /login). */
  logout: (to?: string) => void;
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
    const startToken = getToken();
    if (!startToken) {
      setStatus("anonymous");
      return;
    }
    // The answer is about startToken. If the session changed while it was on its way (a slow first answer while
    // the API wakes up, and "Try the demo" meanwhile), it is ignored: the new session already set the user.
    const stale = () => cancelled || getToken() !== startToken;
    api.auth
      .me()
      .then((u) => {
        if (stale()) return;
        setUser(u);
        setStatus("authenticated");
      })
      .catch((err) => {
        if (stale()) return;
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

  const startDemo = React.useCallback(
    async (role: "student" | "faculty") => {
      const res = await api.demo.session(role);
      setToken(res.token);
      queryClient.clear(); // switching views: nothing cached from the other account
      setUser(res.user);
      setStatus("authenticated");
      return res.user;
    },
    [queryClient],
  );

  const logout = React.useCallback(
    (to: string = "/login") => {
      if (to !== "/login") {
        // Leaving for a public page (exit the demo, or sign up): load it fresh, so the signed-in pages never
        // see the signed-out state first and bounce to /login.
        setToken(null);
        queryClient.clear();
        window.location.assign(to);
        return;
      }
      setToken(null);
      setUser(null);
      setStatus("anonymous");
      queryClient.clear();
      router.replace(to);
    },
    [router, queryClient],
  );

  const readOnly = user?.demo === true;
  setReadOnlySession(readOnly); // read by request(); set during render so the first request already sees it

  const value = React.useMemo<AuthContextValue>(
    () => ({ user, status, login, register, startDemo, logout, isStaff: user?.role === "faculty" || user?.role === "admin" }),
    [user, status, login, register, startDemo, logout],
  );

  return (
    <AuthContext.Provider value={value}>
      <ReadOnlyContext.Provider value={readOnly}>{children}</ReadOnlyContext.Provider>
    </AuthContext.Provider>
  );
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
