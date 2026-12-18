"use client";

/**
 * Project layout: loads the project (useProject) and shows its title, badges, deadline, the Duplicate and Delete
 * actions and ProjectTabs above each tab. Delete shows only for the owner or an admin (the server's rule).
 */

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, ChevronRight, Copy, FolderX, GitBranch, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { HealthBadge, StatusBadge } from "@/components/health";
import { DeleteProjectDialog } from "@/components/project/delete-project-dialog";
import { ProjectTabs } from "@/components/project/project-tabs";
import { useProjectId } from "@/components/project/use-project-id";
import { EmptyState, ErrorState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, isApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { qk, useProject } from "@/lib/queries";
import { cn, countdown, daysUntil, formatDate } from "@/lib/utils";

export default function ProjectLayout({ children }: { children: React.ReactNode }) {
  const id = useProjectId();
  const project = useProject(id);
  const p = project.data;
  const { user } = useAuth();
  const router = useRouter();
  const qc = useQueryClient();
  const [deleting, setDeleting] = React.useState<{ id: number; title: string } | null>(null);
  const duplicate = useMutation({
    mutationFn: (projectId: number) => api.projects.duplicate(projectId),
    onSuccess: (created) => {
      qc.invalidateQueries({ queryKey: qk.projects });
      toast.success("Project duplicated");
      router.push(`/projects/${created.id}`);
    },
    onError: (err) => toast.error("Could not duplicate the project", { description: err instanceof Error ? err.message : undefined }),
  });
  // Same rule as DELETE /api/projects/{id}: the owner or an admin.
  const canDelete = !!p && !!user && (p.owner_id === user.id || user.role === "admin");

  if (project.isError) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
        {isApiError(project.error, 404) ? (
          <EmptyState
            icon={FolderX}
            title="Project not found"
            description="It may have been deleted, or you are not a member of this project."
            action={
              <Button asChild variant="outline">
                <Link prefetch={false} href="/dashboard">Back to projects</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState error={project.error} onRetry={() => project.refetch()} title="Couldn't load this project" />
        )}
      </div>
    );
  }

  const drafts = p?.pending_proposals ?? [];
  const badges = {
    overview: p?.nudges.filter((n) => !n.read).length,
    scope: drafts.filter((d) => d.kind === "scope").length,
    plan: drafts.filter((d) => d.kind === "plan").length,
  };
  const days = p ? daysUntil(p.deadline) : 0;

  return (
    <div className="flex min-h-full flex-col">
      <div className="border-b bg-background/80">
        <div className="mx-auto w-full max-w-6xl px-4 pt-5 sm:px-6">
          <div className="mb-2 flex items-center gap-1 text-xs text-muted-foreground">
            <Link prefetch={false} href="/dashboard" className="hover:text-foreground">
              Projects
            </Link>
            <ChevronRight className="size-3" />
            <span className="truncate">{p ? p.title.split(":")[0] : "…"}</span>
          </div>
          {p ? (
            <div className="flex flex-col gap-3 pb-3 md:flex-row md:items-start md:justify-between">
              <div className="min-w-0">
                <h1 className="font-display-tight text-[clamp(1.6rem,3.2vw,2.5rem)] [line-height:0.95] text-balance">{p.title}</h1>
                <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-muted-foreground">
                  <HealthBadge health={p.health} />
                  <StatusBadge status={p.status} />
                  {p.course && <span>{p.course}</span>}
                  <span>
                    {p.team_size} {p.team_size === 1 ? "person" : "people"} · {p.weekly_hours} h/week each
                  </span>
                  {p.github_url && (
                    <a href={p.github_url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 hover:text-foreground">
                      <GitBranch className="size-3.5" /> {p.github_url.replace(/^https:\/\/github\.com\//, "")}
                    </a>
                  )}
                </div>
              </div>
              <div className="flex shrink-0 items-center justify-between gap-x-4 gap-y-2 md:justify-start">
                <div className="flex items-center gap-2 border-l pl-4 text-xs">
                  <CalendarClock className="size-4 text-muted-foreground" />
                  <div>
                    <div className="text-muted-foreground">Deadline {formatDate(p.deadline)}</div>
                    <div className={cn("font-semibold tabular-nums", days < 0 ? "text-red-500" : days <= 14 ? "text-amber-600 dark:text-amber-400" : "text-foreground")}>
                      {countdown(p.deadline)}
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Button write variant="outline" size="sm" onClick={() => duplicate.mutate(p.id)} loading={duplicate.isPending} aria-label={`Duplicate project ${p.title}`}>
                    <Copy /> <span className="max-sm:hidden">Duplicate</span>
                  </Button>
                  {canDelete && (
                    <Button write variant="outline" size="sm" onClick={() => setDeleting({ id: p.id, title: p.title })} aria-label={`Delete project ${p.title}`}>
                      <Trash2 /> <span className="max-sm:hidden">Delete</span>
                    </Button>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div className="grid gap-2 pb-3">
              <Skeleton className="h-6 w-2/3" />
              <Skeleton className="h-4 w-1/3" />
            </div>
          )}
          <ProjectTabs projectId={id} badges={badges} />
        </div>
      </div>
      <DeleteProjectDialog project={deleting} onOpenChange={(open) => !open && setDeleting(null)} onDeleted={() => router.replace("/dashboard")} />
      <div className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6">{children}</div>
    </div>
  );
}
