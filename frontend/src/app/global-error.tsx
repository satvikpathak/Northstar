"use client";

/** Last safety net, when the root layout itself fails: it renders its own <html>, so styles are kept inline. */

export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          fontFamily: "system-ui, sans-serif",
          background: "#efefef",
          color: "#111",
        }}
      >
        <main
          style={{
            minHeight: "100vh",
            display: "grid",
            placeItems: "center",
            padding: 24,
            textAlign: "center",
          }}
        >
          <div>
            <h1 style={{ fontSize: 18, fontWeight: 500 }}>
              Something went wrong
            </h1>
            <p style={{ fontSize: 14, color: "#555" }}>
              It was not your fault. Try again, or go back to the start.
            </p>
            <p style={{ display: "flex", gap: 8, justifyContent: "center" }}>
              <button
                type="button"
                onClick={() => reset()}
                style={{
                  padding: "8px 16px",
                  borderRadius: 999,
                  border: 0,
                  background: "#111",
                  color: "#fff",
                }}
              >
                Try again
              </button>
              {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a full page load, to start over from a clean state */}
              <a
                href="/"
                style={{
                  padding: "8px 16px",
                  borderRadius: 999,
                  border: "1px solid #ccc",
                  color: "#111",
                  textDecoration: "none",
                }}
              >
                Home
              </a>
            </p>
          </div>
        </main>
      </body>
    </html>
  );
}
