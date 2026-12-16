import { defineConfig } from "vitest/config";

// The Worker only uses web-standard APIs (Request, Response, fetch, streams, crypto), which Node also has,
// so the unit tests run in plain Node with a fake origin passed in as the fetch function.
export default defineConfig({ test: { environment: "node", include: ["test/**/*.test.ts"] } });
