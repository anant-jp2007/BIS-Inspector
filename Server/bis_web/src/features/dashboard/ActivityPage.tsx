"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/components/layout/providers";
import { ActivityList } from "@/components/activity/ActivityList";
import { Empty, ErrorBox, LinkBtn, PageHeader, SkeletonCards } from "@/components/ui/ui";

export default function ActivityPage() {
  const { user, ready } = useAuth();
  const [items, setItems] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { if (user) api.activity(100).then(setItems).catch((e) => setError(e.message)); }, [user]);
  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader eyebrow="Workspace" title="Activity" desc="Everything you searched, opened, selected and generated." />
      {ready && !user ? <Empty title="Sign in to see your activity" action={<LinkBtn href="/login">Sign in</LinkBtn>} />
        : error ? <ErrorBox message={error} /> : !items ? <SkeletonCards n={3} />
        : items.length === 0 ? <Empty title="No activity yet" desc="Start a chat or search for a standard." /> : <div className="card rounded-2xl p-6"><ActivityList items={items} /></div>}
    </div>
  );
}
