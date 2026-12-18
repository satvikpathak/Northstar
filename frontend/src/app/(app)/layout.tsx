/** Layout of every signed-in page: RequireAuth sends anonymous users to /login, AppShell adds the top bar. */

import { DemoModeNotice } from "@/components/ai-key/demo-mode-notice";
import { AppShell } from "@/components/app-shell";
import { DemoBar } from "@/components/demo-bar";
import { FrameGuard } from "@/components/frame-guard";
import { RequireAuth } from "@/components/require-auth";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <RequireAuth>
      <AppShell>
        <DemoBar />
        <DemoModeNotice />
        <FrameGuard>{children}</FrameGuard>
      </AppShell>
    </RequireAuth>
  );
}
