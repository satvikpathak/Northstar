import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Markdown } from "@/components/markdown";
import { stripInvisible } from "@/lib/text";

const html = (md: string) => renderToStaticMarkup(<Markdown>{md}</Markdown>);

describe("agent markdown is inert", () => {
  it("renders raw HTML as text, never as elements", () => {
    const out = html('<img src=x onerror="alert(1)"><script>alert(2)</script><iframe src="https://evil.example"></iframe>');
    expect(out).not.toMatch(/<img|<script|<iframe/);
  });

  it("drops javascript:, data: and vbscript: link targets", () => {
    for (const href of ["javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,<script>alert(1)</script>", "vbscript:x"]) {
      const out = html(`[click](${href})`);
      expect(out).not.toMatch(/href="(?:javascript|data|vbscript):/i);
    }
  });

  it("opens links in a new tab without an opener or referrer", () => {
    expect(html("[x](https://example.com)")).toContain('rel="noreferrer noopener"');
  });

  it("removes bidi controls and zero-width characters that can disguise text or links", () => {
    // "Trojan Source" style: an RLO makes "gpj.exe" display as "exe.jpg"; a zero-width space hides inside a domain.
    const out = html("[github.com/‮gpj.exe](https://git​hub.com/a) and safe⁦text⁩ ﻿");
    expect(out).not.toMatch(/[​‌‎‏‪-‮⁠⁦-⁩﻿]/);
    expect(out).toContain("github.com/gpj.exe");
  });
});

describe("stripInvisible", () => {
  it("keeps ordinary text, emoji sequences (zero-width joiner) and newlines", () => {
    expect(stripInvisible("a‍b 👩‍💻\nnext")).toBe("a‍b 👩‍💻\nnext");
  });

  it("removes the invisible characters", () => {
    expect(stripInvisible("x‮y⁦z⁩​﻿⁠w")).toBe("xyzw");
  });
});
