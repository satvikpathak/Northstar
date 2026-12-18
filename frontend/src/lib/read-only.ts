/**
 * The public read-only demo: a demo session (``user.demo``) may look at everything and run the agents (they
 * replay recorded real runs) and the trained classifiers, but every other write is refused by the server with
 * READ_ONLY_MESSAGE. The app disables those controls (Button ``write``) and explains why, so a visitor never
 * meets an error; request() also stops a write it would refuse before it is sent.
 */

import * as React from "react";

export const READ_ONLY_MESSAGE = "This is a read-only demo. Sign up free to make your own.";
/** Shown on a disabled write control in a demo session. */
export const READ_ONLY_HINT = "Read-only demo: sign up free to do this on your own project.";

// Must match backend app/services/public_demo.py ALLOWED_WRITES (paths without the /api prefix), plus sign-in.
const ALLOWED_WRITES = [
  /^\/projects\/\d+\/chat$/,
  /^\/projects\/\d+\/agents\/[a-z_-]+\/run$/,
  /^\/projects\/\d+\/submissions\/\d+\/review$/,
  /^\/ml\/research-area$/,
  /^\/ml\/task-types$/,
  /^\/demo\/session$/,
  /^\/auth\/(login|register)$/,
];

/** Whether a demo session may send this request (reads always; writes only the allowed ones). */
export function demoMaySend(method: string, path: string): boolean {
  if (["GET", "HEAD", "OPTIONS"].includes(method.toUpperCase())) return true;
  const bare = path.split(/[?#]/)[0];
  return method.toUpperCase() === "POST" && ALLOWED_WRITES.some((re) => re.test(bare));
}

let active = false;
/** Set by AuthProvider: true while a demo session is signed in (read by request()). */
export function setReadOnlySession(on: boolean): void {
  active = on;
}
export function readOnlySession(): boolean {
  return active;
}

export const ReadOnlyContext = React.createContext(false);
/** True in a demo session: write controls are disabled and explained. */
export function useReadOnly(): boolean {
  return React.useContext(ReadOnlyContext);
}
