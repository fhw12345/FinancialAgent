/** Untrusted assistant Markdown boundary; preserve GFM but never load images. */
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { formatReadableMath } from "./mathFormatting";

/** Strip machine-only evidence audit envelopes (`<claims-json>...</claims-json>`)
 *  and 64-char internal evidence hash tags (`[`ev_...`]`) that belong in the
 *  structured dossier backend, never in user-facing Markdown. */
function stripInternalReportMarkup(content: string): string {
  return content
    .replace(/<claims-json>[\s\S]*?<\/claims-json>/gi, "")
    .replace(/\s*\[`?ev_[0-9a-f]{12,}`?\]/gi, "")
    .replace(/\s*`ev_[0-9a-f]{12,}`/gi, "")
    .replace(/<\/?(?:details|summary|strong|em|b|i|br)\b[^>]*>/gi, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export function AssistantMarkdown({ children }: { children: string }) {
  const normalized = formatReadableMath(stripInternalReportMarkup(children));
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      disallowedElements={["img"]}
      components={{
        h1: ({ children }) => (
          <h1 className="text-xl font-bold mb-3 text-gray-900">{children}</h1>
        ),
        h2: ({ children }) => (
          <h2 className="text-lg font-bold mb-3 text-gray-900">{children}</h2>
        ),
        h3: ({ children }) => (
          <h3 className="text-base font-bold mt-4 mb-2 text-slate-900">
            {children}
          </h3>
        ),
        h4: ({ children }) => (
          <h4 className="text-sm font-bold mt-3 mb-1.5 text-slate-900">
            {children}
          </h4>
        ),
        hr: () => <hr className="my-4 border-slate-200" />,
        p: ({ children }) => (
          <p className="mb-3 last:mb-0 leading-relaxed text-sm">{children}</p>
        ),
        ul: ({ children }) => (
          <ul className="list-disc list-inside mb-3 space-y-2 ml-2">
            {children}
          </ul>
        ),
        ol: ({ children }) => (
          <ol className="list-decimal list-inside mb-3 space-y-2 ml-2">
            {children}
          </ol>
        ),
        li: ({ children }) => (
          <li className="text-sm leading-relaxed">{children}</li>
        ),
        strong: ({ children }) => (
          <strong className="font-semibold text-gray-900">{children}</strong>
        ),
        a: ({ href, children }) => (
          <a
            className="text-blue-600 underline hover:text-blue-800"
            href={href}
            target="_blank"
            rel="noopener noreferrer"
          >
            {children}
          </a>
        ),
        code: ({ className, children, ...props }) => {
          const isInline = !className;
          return isInline ? (
            <code
              className="bg-slate-100 text-slate-900 border border-slate-200/80 px-1.5 py-0.5 rounded text-xs font-mono"
              {...props}
            >
              {children}
            </code>
          ) : (
            <code
              className={`block bg-[#111622] text-slate-100 p-3.5 rounded-lg text-xs font-mono overflow-x-auto ${className}`}
              {...props}
            >
              {children}
            </code>
          );
        },
        pre: ({ children }) => (
          <pre className="mb-3 rounded overflow-hidden">{children}</pre>
        ),
        blockquote: ({ children }) => (
          <blockquote className="border-l-4 border-blue-500 pl-4 my-3 italic text-gray-700">
            {children}
          </blockquote>
        ),
        table: ({ children, style }) => (
          <div className="overflow-x-auto mb-3.5 rounded-lg border border-slate-200">
            <table
              style={style}
              className="min-w-full border-collapse text-xs font-sans tabular-nums"
            >
              {children}
            </table>
          </div>
        ),
        thead: ({ children, style }) => (
          <thead style={style} className="bg-slate-50 border-b border-slate-200">
            {children}
          </thead>
        ),
        tbody: ({ children, style }) => (
          <tbody style={style} className="divide-y divide-slate-100 bg-white">
            {children}
          </tbody>
        ),
        tr: ({ children, style }) => (
          <tr style={style} className="hover:bg-slate-50/70 transition-colors">
            {children}
          </tr>
        ),
        th: ({ children, style }) => (
          <th
            style={style}
            className="px-3.5 py-2 text-left text-[11px] font-semibold uppercase tracking-wide text-slate-500"
          >
            {children}
          </th>
        ),
        td: ({ children, style }) => (
          <td
            style={style}
            className="px-3.5 py-2 text-slate-800"
          >
            {children}
          </td>
        ),
        details: ({ children }) => (
          <details className="my-3 border border-gray-300 rounded-lg p-3 bg-gray-50">
            {children}
          </details>
        ),
        summary: ({ children }) => (
          <summary className="cursor-pointer font-medium text-blue-700 hover:text-blue-900 select-none">
            {children}
          </summary>
        ),
      }}
    >
      {normalized}
    </ReactMarkdown>
  );
}
