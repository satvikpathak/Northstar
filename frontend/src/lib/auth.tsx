"use client";

/** Auth context: AuthProvider loads the user from the stored token; useAuth gives login, register and logout. */

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { api, isApiError } from "./api";
import { ReadOnlyContext, setReadOnlySession } from "./read-only";
import { getToken, onUnauthorized, setToken, storageChangesSession } from "./token";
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

  // Bumped whenever this tab sets the session itself (login, register, demo, logout) or starts a new check: an
  // answer from an older check then changes nothing.
  const generation = React.useRef(0);
  // The token this tab last checked or set itself: a storage event that leaves the same token changes nothing.
  const known = React.useRef<string | null>(null);

  /** Load the user for the token in storage now. */
  const resolveSession = React.useCallback(() => {
    const gen = ++generation.current;
    const token = getToken();
    known.current = token;
    if (!token) {
      setUser(null);
      setStatus("anonymous");
      return;
    }
    // The answer is about this token. If another tab changed the session while it was on its way (a slow answer
    // while the API wakes up), check again with the token there now rather than waiting forever.
    const settle = (apply: () => void) => {
      if (gen !== generation.current) return;
      if (getToken() !== token) resolveSession();
      else apply();
    };
    api.auth
      .me()
      .then((u) =>
        settle(() => {
          setUser(u);
          setStatus("authenticated");
        }),
      )
      .catch((err) =>
        settle(() => {
          if (isApiError(err, 401)) {
            setToken(null);
            known.current = null; // a later sign-in elsewhere with any token is then a change
          }
          setUser(null);
          setStatus("anonymous");
        }),
      );
  }, []);

  React.useEffect(() => {
    resolveSession();
    // Another tab signed in, out, or as someone else: nothing cached from the old account, and load the new one.
    const onStorage = (e: StorageEvent) => {
      if (!storageChangesSession(e, known.current)) return;
      queryClient.clear();
      setUser(null); // the old account must not show while the new one loads
      setStatus("loading");
      resolveSession();
    };
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener("storage", onStorage);
      // A counter, not a DOM node: bumping the live value is the point (answers still on their way are dropped).
      // eslint-disable-next-line react-hooks/exhaustive-deps
      generation.current++;
    };
  }, [resolveSession, queryClient]);

  React.useEffect(() => {
    onUnauthorized(() => {
      known.current = null;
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
    generation.current++;
    setToken(res.token);
    known.current = res.token;
    setUser(res.user);
    setStatus("authenticated");
    return res.user;
  }, []);

  const register = React.useCallback(async (input: RegisterInput) => {
    const res = await api.auth.register(input);
    generation.current++;
    setToken(res.token);
    known.current = res.token;
    setUser(res.user);
    setStatus("authenticated");
    return res.user;
  }, []);

  const startDemo = React.useCallback(
    async (role: "student" | "faculty") => {
      const res = await api.demo.session(role);
      generation.current++;
      setToken(res.token);
      known.current = res.token;
      queryClient.clear(); // switching views: nothing cached from the other account
      setUser(res.user);
      setStatus("authenticated");
      return res.user;
    },
    [queryClient],
  );

  const logout = React.useCallback(
    (to: string = "/login") => {
      generation.current++;
      known.current = null;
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
    () => ({
      user,
      status,
      login,
      register,
      startDemo,
      logout,
      isStaff: user?.role === "faculty" || user?.role === "admin",
    }),
    [user, status, login, register, startDemo, logout],
  );

  return (
    <AuthContext.Provider value={value}>
      <ReadOnlyContext.Provider value={readOnly}>
        {children}
      </ReadOnlyContext.Provider>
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
      if (
        url.origin !== window.location.origin ||
        url.pathname.startsWith("//")
      )
        return null;
      return url.pathname + url.search + url.hash;
    } catch {
      return null;
    }
  }
  return next;
}
