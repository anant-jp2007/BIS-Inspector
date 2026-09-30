export type StdType =
  | "specification" | "test_method" | "sampling" | "terminology" | "code_of_practice"
  | "safety" | "installation" | "design" | "general";

export type Evidence = { section: string; pages: number[]; snippet: string; chunk_id?: string; kind?: string; standard_id?: string };

export type RelatedStd = { is_number: string; title: string; type: StdType; type_label: string; relation: string; indexed: boolean };

export type Compliance = { available: boolean; bis_certification?: any; crs?: boolean; hallmarking?: boolean; mandatory?: boolean; demo?: boolean };

export type Recommendation = {
  is_number: string;
  title: string;
  year?: number | string | null;
  type: StdType;
  type_label: string;
  tags?: string[];
  reason?: string;
  matches?: string[];
  confidence?: number;
  matched_section?: string;
  source?: "exact" | "content" | "catalogue";
  indexed: boolean;
  content_status?: "indexed" | "catalogue_only";
  dept?: string;
  committee?: string;
  committee_title?: string;
  evidence?: Evidence[];
  related?: RelatedStd[];
  compliance?: Compliance;
  latest_edition?: string;
};

export type BasketItem = Pick<Recommendation, "is_number" | "title" | "type" | "type_label" | "indexed"> &
  Partial<Pick<Recommendation, "year" | "reason" | "dept" | "committee" | "confidence" | "matched_section" | "latest_edition">>;

export type User = { id: string; name: string; email: string; organization?: string };

export type ChatMsg = {
  role: "user" | "assistant";
  content: string;
  recommendations?: Recommendation[];
  citations?: Evidence[];
  notices?: { is_number: string; title?: string; status: string; message: string }[];
  warning?: string | null;
  pending?: boolean;
};
