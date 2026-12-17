/** Settings page helpers: the typed confirmations and the "Download my data" file (GET /api/account/export). */

import { api } from "./api";
import { saveFile } from "./utils";

/** The file name of the data export. The API sends the same name in its Content-Disposition header. */
export const EXPORT_FILE_NAME = "northstar-export.json";

/** A typed confirmation matches when it equals the expected text, ignoring spaces at either end. Case counts. */
export function typedConfirmMatches(typed: string, expected: string): boolean {
  const want = expected.trim();
  return want !== "" && typed.trim() === want;
}

/** Fetch everything the API holds about you and save it as a JSON file. */
export async function downloadMyData(): Promise<void> {
  const data = await api.account.exportData();
  saveFile(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }), EXPORT_FILE_NAME);
}
