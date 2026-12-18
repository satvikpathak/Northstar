import { describe, expect, it } from "vitest";
import { emptyRun, type RunNode } from "@/lib/trace";
import { workersOf } from "../agents-at-work";

function run(agent: string, status: RunNode["status"], children: RunNode[] = []): RunNode {
  return {
    ...emptyRun(agent),
    status,
    items: children.map((child, i) => ({ kind: "delegate" as const, id: `d${i}`, toAgent: child.agent, task: "", childRunId: null, child })),
  };
}

describe("workersOf", () => {
  it("lists the run's agent, then each delegation depth-first, in order", () => {
    const root = run("mentor", "running", [run("scope", "done"), run("planner", "running", [run("datasets", "pending")])]);
    expect(workersOf(root, true).map((w) => [w.agent, w.state, w.depth])).toEqual([
      ["mentor", "working", 0],
      ["scope", "done", 1],
      ["planner", "working", 1],
      ["datasets", "working", 2],
    ]);
  });

  it("records who handed each agent its work", () => {
    const root = run("mentor", "done", [run("planner", "done", [run("datasets", "done")]), run("scope", "done")]);
    expect(workersOf(root, false).map((w) => [w.agent, w.parent, w.parentKey])).toEqual([
      ["mentor", null, null],
      ["planner", "mentor", "root"],
      ["datasets", "planner", "root/d0"],
      ["scope", "mentor", "root"],
    ]);
  });

  it("marks agents still open when the stream has ended as stopped, and failures as stopped", () => {
    const root = run("mentor", "running", [run("scope", "failed")]);
    expect(workersOf(root, false).map((w) => w.state)).toEqual(["stopped", "stopped"]);
  });

  it("skips delegations whose child run has not arrived", () => {
    const root = run("mentor", "done");
    root.items = [{ kind: "delegate", id: "x", toAgent: "scope", task: "", childRunId: 7, child: null }];
    expect(workersOf(root, false).map((w) => w.agent)).toEqual(["mentor"]);
  });
});
