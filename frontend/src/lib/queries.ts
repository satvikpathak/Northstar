"use client";

/** React Query keys (qk) and the shared project and checklist query hooks. */

import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export const qk = {
  projects: ["projects"] as const,
  project: (id: number | string) => ["project", String(id)] as const,
  scope: (id: number | string) => ["project", String(id), "scope"] as const,
  datasets: (id: number | string) => ["project", String(id), "datasets"] as const,
  papers: (id: number | string) => ["project", String(id), "papers"] as const,
  milestones: (id: number | string) => ["project", String(id), "milestones"] as const,
  proposals: (id: number | string) => ["project", String(id), "proposals"] as const,
  reviews: (id: number | string) => ["project", String(id), "reviews"] as const,
  submissions: (id: number | string) => ["project", String(id), "submissions"] as const,
  // Not under ["project", id]: project-wide invalidations must not refetch a live conversation.
  chat: (id: number | string) => ["chat", String(id)] as const,
  runs: (id: number | string) => ["project", String(id), "runs"] as const,
  nudges: (id: number | string) => ["project", String(id), "nudges"] as const,
  review: (rid: number | string) => ["review", String(rid)] as const,
  run: (rid: number | string) => ["run", String(rid)] as const,
  checklists: ["checklists"] as const,
  agents: ["admin", "agents"] as const,
  tools: ["admin", "tools"] as const,
  faculty: ["faculty", "overview"] as const,
  usage: ["stats", "usage"] as const,
};

export const useProjects = () => useQuery({ queryKey: qk.projects, queryFn: api.projects.list });
export const useProject = (id: string) => useQuery({ queryKey: qk.project(id), queryFn: () => api.projects.get(id) });
export const useChecklists = () => useQuery({ queryKey: qk.checklists, queryFn: api.checklists.list, staleTime: 60_000 });
