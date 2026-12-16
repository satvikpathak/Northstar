// Worker entry point. Only the handler is exported here: workerd treats every named export of the main module as
// an entrypoint and refuses to start if one is a plain constant, so the logic and its constants live in proxy.ts.
import { type Env, handle, handleScheduled } from "./proxy";

export default {
  fetch(request: Request, env: Env): Promise<Response> {
    return handle(request, env);
  },
  scheduled(controller: ScheduledController, env: Env, ctx: ExecutionContext): void {
    ctx.waitUntil(handleScheduled(controller.cron, env));
  },
} satisfies ExportedHandler<Env>;
