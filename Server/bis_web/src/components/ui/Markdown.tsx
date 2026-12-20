"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Renders LLM markdown (incl. GFM tables) as styled HTML. Raw HTML in the source is not rendered. */
function clean(md: string) {
  // LLMs sometimes put <br> inside table cells; raw HTML is not rendered, so turn it into a separator.
  return (md || "").replace(/\s*<br\s*\/?>\s*/gi, " · ").replace(/<\/?(?:b|strong|i|em|u|span|p|div)[^>]*>/gi, "");
}

export default function Markdown({ children }: { children: string }) {
  return (
    <div className="md text-[14px] leading-6">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          table: ({ children }) => (
            <div className="my-3 overflow-x-auto rounded-lg border border-[var(--line)]">
              <table className="w-full border-collapse text-[13px]">{children}</table>
            </div>
          ),
          a: ({ href, children }) => <a href={href} target="_blank" rel="noreferrer" className="text-[var(--blue)] underline">{children}</a>,
        }}
      >
        {clean(children)}
      </ReactMarkdown>
    </div>
  );
}
