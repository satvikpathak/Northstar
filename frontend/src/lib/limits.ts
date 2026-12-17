/**
 * Frontend limits that must match the backend (backend/app/config.py and backend/app/schemas.py).
 * If you change a value here, change the backend value too, or the two sides will disagree.
 */

/** Largest PDF upload in MB. Must match backend `max_upload_mb` (env MAX_UPLOAD_MB); the API returns 413 above it. */
export const MAX_UPLOAD_MB = 20;

/** Shortest project idea the new-project form accepts. Frontend only: the backend allows 1 character. */
export const IDEA_MIN_CHARS = 20;

/**
 * GitHub repository link the new-project form accepts. Must match backend `normalize_github_repo_url`
 * (GITHUB_REPO_RE in backend/app/schemas.py). This quick check is not identical: the backend has the final
 * say (422 on a link it rejects).
 */
export const GITHUB_REPO_PATTERN = /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/?$/;

/** Labels returned per trained model when the caller gives no top_k. Must match backend `trained_models_top_k`. */
export const TRAINED_TOP_K = 5;

/** Text is cut to this many characters before it is sent to a trained model. Must match backend `trained_models_max_chars`. */
export const TRAINED_MAX_CHARS = 8000;

/** Longest password the API accepts when you confirm account deletion. Must match backend `DeleteAccountIn` (max_length 128). */
export const PASSWORD_MAX_CHARS = 128;

/** What you type on the Settings page to confirm deleting your account. Frontend only (the API needs the password). */
export const DELETE_ACCOUNT_PHRASE = "delete my account";

// The wake-up waits (WAKE_GIVE_UP_MS and friends) stay in src/lib/api.ts. They pair with the edge worker's
// WAKE_RETRY_AFTER_S (edge/src/proxy.ts), which sets the Retry-After header while the API wakes up.
