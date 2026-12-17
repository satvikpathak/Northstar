/** Small shared helpers: class names, date parsing and formatting, countdowns, money and token formats. */

import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** Save a Blob as a file download (a temporary object URL on a hidden link). */
export function saveFile(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = fileName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const DAY_MS = 86_400_000;

/** Parse an ISO date (YYYY-MM-DD) as a local calendar date, avoiding UTC shifts. */
export function parseDate(value: string): Date {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [y, m, d] = value.split("-").map(Number);
    return new Date(y, m - 1, d);
  }
  return new Date(value);
}

/**
 * Parse a backend timestamp. SQLite-backed SQLModel returns naive datetimes (no offset) that are UTC;
 * treat a missing offset as UTC instead of browser-local time.
 */
export function parseTimestamp(value: string): Date {
  if (/T\d{2}:\d{2}/.test(value) && !/(Z|[+-]\d{2}:?\d{2})$/i.test(value)) return new Date(`${value}Z`);
  return new Date(value);
}

export function toISODate(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function startOfToday(): Date {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

export function daysBetween(a: Date, b: Date): number {
  return Math.round((b.getTime() - a.getTime()) / DAY_MS);
}

export function addDays(date: Date, days: number): Date {
  const next = new Date(date);
  next.setDate(next.getDate() + days);
  return next;
}

/** Whole days from today until the given date (negative when overdue). */
export function daysUntil(value: string): number {
  return daysBetween(startOfToday(), parseDate(value));
}

export function formatDate(value: string | null | undefined, opts?: Intl.DateTimeFormatOptions): string {
  if (!value) return "-";
  return parseDate(value).toLocaleDateString(undefined, opts ?? { day: "numeric", month: "short", year: "numeric" });
}

export function formatShortDate(value: string | null | undefined): string {
  return formatDate(value, { day: "numeric", month: "short" });
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "-";
  return parseTimestamp(value).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function timeAgo(value: string | null | undefined): string {
  if (!value) return "-";
  const diff = Date.now() - parseTimestamp(value).getTime();
  const sec = Math.round(diff / 1000);
  if (sec < 45) return "just now";
  const min = Math.round(sec / 60);
  if (min < 60) return `${min}m ago`;
  const hr = Math.round(min / 60);
  if (hr < 24) return `${hr}h ago`;
  const day = Math.round(hr / 24);
  if (day < 30) return `${day}d ago`;
  return formatDate(value);
}

export function countdown(value: string): string {
  const days = daysUntil(value);
  if (days === 0) return "Due today";
  if (days < 0) return `${Math.abs(days)}d overdue`;
  if (days < 14) return `${days}d left`;
  const weeks = Math.floor(days / 7);
  return `${weeks}w ${days % 7}d left`;
}

export function formatUsd(value: number | null | undefined): string {
  const v = value ?? 0;
  if (v > 0 && v < 0.01) return `$${v.toFixed(4)}`;
  return `$${v.toFixed(2)}`;
}

export function formatTokens(value: number | null | undefined): string {
  const v = value ?? 0;
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1000) return `${(v / 1000).toFixed(1)}k`;
  return String(v);
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return "-";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(1)}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${Math.round(s % 60)}s`;
}

export function durationBetween(start: string | null | undefined, end: string | null | undefined): number | null {
  if (!start || !end) return null;
  return parseTimestamp(end).getTime() - parseTimestamp(start).getTime();
}

export function titleCase(value: string): string {
  return value.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}
