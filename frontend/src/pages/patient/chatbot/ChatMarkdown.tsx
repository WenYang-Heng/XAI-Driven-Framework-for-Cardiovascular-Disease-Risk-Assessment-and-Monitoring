import type { ReactNode } from "react";

/**
 * Renders the small Markdown subset the chatbot is asked to use: paragraphs, "- " bullet lists,
 * "1. " numbered lists and **bold**. Everything is rendered as React text nodes (never as HTML),
 * so model output cannot inject markup. Works on partial text while a reply is streaming.
 */
export function ChatMarkdown({ text }: { text: string }) {
  return <div className="grid gap-2">{toBlocks(text).map(renderBlock)}</div>;
}

type Block =
  | { kind: "paragraph"; lines: string[] }
  | { kind: "bullets"; items: string[] }
  | { kind: "numbers"; items: string[] };

const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBERED = /^\s*\d{1,2}[.)]\s+(.*)$/;
const HEADING = /^\s*#{1,6}\s+(.*)$/;

function toBlocks(text: string): Block[] {
  const blocks: Block[] = [];
  for (const rawLine of text.replace(/\r\n/g, "\n").split("\n")) {
    const line = rawLine.replace(HEADING, "**$1**");
    const last = blocks[blocks.length - 1];
    const bullet = line.match(BULLET);
    const numbered = bullet ? null : line.match(NUMBERED);

    if (!line.trim()) {
      blocks.push({ kind: "paragraph", lines: [] });
    } else if (bullet) {
      if (last?.kind === "bullets") last.items.push(bullet[1]);
      else blocks.push({ kind: "bullets", items: [bullet[1]] });
    } else if (numbered) {
      if (last?.kind === "numbers") last.items.push(numbered[1]);
      else blocks.push({ kind: "numbers", items: [numbered[1]] });
    } else if (last?.kind === "paragraph") {
      last.lines.push(line.trim());
    } else {
      blocks.push({ kind: "paragraph", lines: [line.trim()] });
    }
  }
  return blocks.filter((block) => (block.kind === "paragraph" ? block.lines.length > 0 : block.items.length > 0));
}

function renderBlock(block: Block, index: number) {
  if (block.kind === "bullets") {
    return (
      <ul key={index} className="grid list-disc gap-1 pl-5 marker:text-cyan-600">
        {block.items.map((item, itemIndex) => (
          <li key={itemIndex}>{renderInline(item)}</li>
        ))}
      </ul>
    );
  }
  if (block.kind === "numbers") {
    return (
      <ol key={index} className="grid list-decimal gap-1 pl-5 marker:font-semibold marker:text-cyan-700">
        {block.items.map((item, itemIndex) => (
          <li key={itemIndex}>{renderInline(item)}</li>
        ))}
      </ol>
    );
  }
  return <p key={index}>{renderInline(block.lines.join(" "))}</p>;
}

function renderInline(text: string): ReactNode[] {
  // Split on **bold** spans; an unclosed "**" while streaming is shown as plain text.
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, index) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4 ? (
      <strong key={index} className="font-semibold text-slate-900">
        {part.slice(2, -2)}
      </strong>
    ) : (
      part
    ),
  );
}
