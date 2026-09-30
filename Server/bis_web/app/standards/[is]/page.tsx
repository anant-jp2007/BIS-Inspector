import { redirect } from "next/navigation";

// Legacy route: IS numbers contain ':' and '/', so the detail page uses /standard?id=...
export default async function LegacyStandardRoute({ params }: { params: Promise<{ is: string }> }) {
  const { is } = await params;
  redirect(`/standard?id=${encodeURIComponent(decodeURIComponent(is))}`);
}
