"use client";
import { Fragment } from "react";
import { cn, stripIncompleteMarkers } from "@/lib/utils";

const MARKER_RE = /\[doc:([A-Za-z0-9_\-]+)(?::p(\d+))?:([A-Za-z0-9_\-]+)\]/g;

interface Props {
  text: string;
  onClickMarker?: (chunkId: string) => void;
  selectedChunkId?: string | null;
}

export function CitationRenderer({ text: rawText, onClickMarker, selectedChunkId }: Props) {
  // Drop any truncated "[doc:..." fragments left over from older memos created before
  // the backend postprocess fix landed. New memos shouldn't have any.
  const text = stripIncompleteMarkers(rawText);
  const nodes: React.ReactNode[] = [];
  let cursor = 0;
  let match: RegExpExecArray | null;
  let i = 0;
  // reset state by creating local regex
  const re = new RegExp(MARKER_RE.source, "g");
  while ((match = re.exec(text)) !== null) {
    if (match.index > cursor) nodes.push(<Fragment key={`t-${i}`}>{text.slice(cursor, match.index)}</Fragment>);
    const chunkId = match[3];
    nodes.push(
      <span
        key={`m-${i}`}
        className={cn("citation-pill", selectedChunkId === chunkId && "bg-primary text-primary-foreground")}
        onClick={() => onClickMarker?.(chunkId)}
        title={match[0]}
      >
        p{match[2] || "?"}·{chunkId.slice(0, 6)}
      </span>
    );
    cursor = match.index + match[0].length;
    i++;
  }
  if (cursor < text.length) nodes.push(<Fragment key="tail">{text.slice(cursor)}</Fragment>);
  return <span className="leading-relaxed">{nodes}</span>;
}
