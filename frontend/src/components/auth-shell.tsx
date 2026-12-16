/** Centred card layout shared by the login and register pages. */

import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";

export function AuthShell({ title, subtitle, children, footer }: { title: string; subtitle: string; children: React.ReactNode; footer: React.ReactNode }) {
  return (
    <div className="relative isolate flex min-h-dvh flex-col overflow-x-hidden">
      <header className="relative flex items-start justify-between px-4 pt-5 sm:px-6">
        <Logo className="text-[18px]" />
        <ThemeToggle />
      </header>
      <main className="relative flex flex-1 items-start justify-center px-4 pt-[9vh] pb-12">
        <div className="w-full max-w-sm">
          <div className="mb-8">
            <h1 className="font-display-tight text-[clamp(2.5rem,7vw,3.5rem)]">{title}</h1>
            <p className="mt-3 text-sm text-muted-foreground">{subtitle}</p>
          </div>
          <div className="border-t pt-6">{children}</div>
          <div className="mt-6 border-t pt-5 text-sm text-muted-foreground">{footer}</div>
        </div>
      </main>
    </div>
  );
}
