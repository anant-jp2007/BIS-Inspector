import type { StdType } from "./types";

export const TYPE_ICON: Record<StdType, string> = {
  specification: "clipboard-list", test_method: "flask-conical", sampling: "test-tube-diagonal", terminology: "book-open",
  code_of_practice: "scroll-text", safety: "hard-hat", installation: "wrench", design: "ruler", general: "file-text",
};

export const TYPE_META: Record<StdType, { label: string; color: string; bg: string }> = {
  specification:    { label: "Product specification", color: "#2b4c6f", bg: "#e8eef5" },
  test_method:      { label: "Test method",           color: "#1f6b5c", bg: "#e3f1ec" },
  sampling:         { label: "Sampling",              color: "#6b4e9b", bg: "#efe9f7" },
  terminology:      { label: "Terminology",           color: "#56606b", bg: "#eceef0" },
  code_of_practice: { label: "Code of practice",      color: "#9a5b0c", bg: "#f7eddc" },
  safety:           { label: "Safety",                color: "#a6291f", bg: "#f7e4e2" },
  installation:     { label: "Installation & maintenance", color: "#7a5a2e", bg: "#f1ebe1" },
  design:           { label: "Design",                color: "#3d5a98", bg: "#e6ebf7" },
  general:          { label: "General",               color: "#6b7075", bg: "#efefec" },
};

export const TYPE_ORDER: StdType[] = [
  "specification", "test_method", "sampling", "code_of_practice", "installation", "safety", "design", "terminology", "general",
];

export function typeMeta(t?: string) {
  return TYPE_META[(t as StdType) || "general"] || TYPE_META.general;
}
