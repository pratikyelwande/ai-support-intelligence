import { useMutation } from "@tanstack/react-query";
import { BookOpen, Sparkles } from "lucide-react";
import { api, cache, useResource, type Answer, type Hit } from "./api";
import { Button, Failure } from "./ui";

export type LibraryState = {
  revision: number;
  fresh: boolean;
  active: number;
  chunks: number;
  threshold: number;
  index_id: string | null;
  runtime: string;
  model: string | null;
};
export function availability(status: LibraryState) {
  if (status.runtime === "off")
    return "Policy search is off. Enable a local model to use it.";
  if (status.runtime !== "loaded")
    return "Policy models could not load. Check the API configuration.";
  if (!status.active) return "Add an active policy to begin.";
  if (!status.fresh)
    return "Rebuild the index to make the latest policies searchable.";
  return null;
}
export function abstention(reason: string) {
  switch (reason) {
    case "manual_review":
      return "This question needs a manual review. Check for private details or requests for account actions.";
    case "insufficient_evidence":
      return "No policy matched closely enough. Write a reply manually.";
    case "unsafe_source":
      return "A policy contains potentially unsafe content. Ask an administrator to review it.";
    default:
      return "The model could not select a supporting passage.";
  }
}
export function Source({
  hit,
  selected = false,
}: {
  hit: Hit;
  selected?: boolean;
}) {
  return (
    <div className={"policy-source " + (selected ? "cited" : "")}>
      <div className="spread">
        <strong className="flex items-center gap-2">
          <BookOpen size={16} />
          {hit.title}
        </strong>
        <span className="meta">
          {selected && "Cited · "}
          {hit.score.toFixed(3)} cosine
        </span>
      </div>
      <p className="meta muted">{hit.source}</p>
      <p>{hit.text}</p>
    </div>
  );
}
export function Suggest({ id }: { id: number }) {
  const info = useResource<LibraryState>("/knowledge/status");
  const request = useMutation({
    mutationFn: () => api<Answer>("/ai/respond", "POST", { ticket_id: id }),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: ["/tickets/" + id] });
    },
  });
  if (!info.data || availability(info.data)) return null;
  return (
    <div className="stack">
      <Button
        variant="outline"
        onClick={() => request.mutate()}
        disabled={request.isPending}
      >
        <Sparkles />
        {request.isPending ? "Checking policies…" : "Draft from policies"}
      </Button>
      {request.error && <Failure error={request.error} />}
      {request.data?.reason && (
        <p className="muted" role="status">
          {abstention(request.data.reason)}
        </p>
      )}
    </div>
  );
}
