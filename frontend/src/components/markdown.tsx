/** Safe markdown renderer for agent output (react-markdown with GFM, invisible characters stripped). */

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { stripInvisible } from "@/lib/text";
import { cn } from "@/lib/utils";

// Agent output is untrusted text. react-markdown renders no raw HTML (there is no rehype-raw here) and its default
// urlTransform drops javascript:, data: and other non-web link targets; invisible bidi/zero-width characters are
// removed first so text and links show what they really say.

export function Markdown({ children, className }: { children: string; className?: string }) {
  return (
    <div className={cn("prose-agent", className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children: c }) => (
            <a href={href} target="_blank" rel="noreferrer noopener">
              {c}
            </a>
          ),
        }}
      >
        {stripInvisible(children)}
      </ReactMarkdown>
    </div>
  );
}
