import { it, expect } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Source, availability, abstention } from "./evidence";

it("keeps the playground unavailable for stale, empty or disabled knowledge", () => {
  const state = {
    revision: 1,
    index_id: "id",
    runtime: "loaded",
    active: 3,
    fresh: true,
    chunks: 5,
    model: "local",
    threshold: 0.45,
  };
  expect(availability(state)).toBeNull();
  expect(availability({ ...state, active: 0 })).toContain("active policy");
  expect(availability({ ...state, fresh: false })).toContain("Rebuild");
  expect(availability({ ...state, runtime: "off" })).toContain("off");
  expect(availability({ ...state, runtime: "unavailable" })).toContain(
    "could not load",
  );
});
it("shows the source and score as text without rendering policy HTML", () => {
  const html = renderToStaticMarkup(
    <Source
      selected
      hit={{
        title: "<i>Title</i>",
        text: "<script>test</script>",
        source: "D2-v3-C1",
        score: 0.6531,
      }}
    />,
  );
  expect(html).toContain("D2-v3-C1");
  expect(html).toContain("0.653");
  expect(html).toContain("Cited");
  expect(html).not.toContain("<script>");
  expect(html).toContain("&lt;i&gt;Title");
});
it("distinguishes weak matches, unsafe sources and manual review", () => {
  expect(abstention("insufficient_evidence")).toContain("No policy");
  expect(abstention("unsafe_source")).toContain("unsafe");
  expect(abstention("manual_review")).toContain("manual review");
  expect(abstention("model_abstained")).toContain("could not select");
});
