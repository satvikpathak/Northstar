/** /admin has no page of its own: it redirects to /admin/agents. */

import { redirect } from "next/navigation";

export default function AdminIndex() {
  redirect("/admin/agents");
}
