/**
 * Characters that change how text looks without being visible: bidi embeddings, overrides and isolates
 * (U+202A-U+202E, U+2066-U+2069), the LRM/RLM marks, zero-width space and non-joiner, word joiner and the BOM.
 * In agent output they can disguise a file name or a link ("Trojan Source": an RLO turns "gpj.exe" into "exe.jpg")
 * or hide a character inside a domain. The zero-width joiner (U+200D) stays: emoji sequences need it.
 * The API strips the same set from names and titles (backend/app/schemas.py).
 */
const INVISIBLE = /[​‌‎‏‪-‮⁠⁦-⁩﻿]/g;

export function stripInvisible(text: string): string {
  return text.replace(INVISIBLE, "");
}
