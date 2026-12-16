// OpenNext for Cloudflare (https://opennext.js.org/cloudflare): turns the Next.js build into the northstar-web Worker.
// No incremental cache (R2/KV): every page renders per request anyway, because each one carries its own CSP nonce
// (src/middleware.ts), so there is nothing to cache and no storage to pay for.
import { defineCloudflareConfig } from "@opennextjs/cloudflare";

export default defineCloudflareConfig({});
