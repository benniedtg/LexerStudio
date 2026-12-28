"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { FEATURES, Icon } from "@/components/features";
import { PageCount } from "@/components/PageCount";
import { getPageCounts } from "@/lib/api";
import type { PageCounts } from "@/lib/types";
import { useCanSplit } from "@/lib/useCanSplit";

const CARDS = ["parse", "extract", "split", "notebooks"] as const;

const greetingAt = (hour: number) =>
  hour < 5 || hour >= 18 ? "Good evening." : hour < 12 ? "Good morning." : "Good afternoon.";

export function HomeView() {
  const canSplit = useCanSplit();
  const [greeting, setGreeting] = useState("\u00a0"); // the hour is the visitor's, unknown until the page runs
  const [counts, setCounts] = useState<PageCounts | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let ignore = false;
    setTimeout(() => setGreeting(greetingAt(new Date().getHours())), 0);
    getPageCounts(Intl.DateTimeFormat().resolvedOptions().timeZone).then(
      (c) => {
        if (ignore) return;
        setCounts(c);
        setError(null);
      },
      (e) => !ignore && setError(e instanceof Error ? e.message : String(e)),
    );
    return () => {
      ignore = true;
    };
  }, []);

  return (
    <main className="h-full overflow-auto px-6 py-8 md:py-12">
      <div className="mx-auto max-w-4xl space-y-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="text-2xl font-semibold tracking-tight">{greeting}</h1>
          <Link href="/parse" className="flex h-9 items-center rounded-xl px-3.5 text-sm font-medium btn-primary">
            Parse a document
          </Link>
        </div>

        <ul className="grid gap-4 sm:grid-cols-2">
          {CARDS.map((key) => {
            const { label, sentence, icon } = FEATURES[key];
            const soon = key === "split" && canSplit === false;
            const card = (
              <>
                <span className={`mb-3 grid size-10 place-items-center rounded-xl ${soon ? "bg-shade" : "bg-accent/15 text-accent"}`}>
                  <Icon>{icon}</Icon>
                </span>
                <span className={`block font-medium ${soon ? "" : "text-ink"}`}>
                  {label}
                  {soon && <span className="ml-2 text-xs font-normal">coming soon</span>}
                </span>
                <span className="mt-0.5 block text-sm">{sentence}</span>
              </>
            );
            return (
              <li key={key}>
                {soon ? (
                  <div className="h-full rounded-2xl p-4 text-ink-muted/70 edged">{card}</div>
                ) : (
                  <Link href={`/${key}`} className="block h-full rounded-2xl bg-panel p-4 text-ink-muted edged transition hover:edged-strong active:bg-shade">
                    {card}
                  </Link>
                )}
              </li>
            );
          })}
        </ul>

        <section aria-label="Usage this month">
          {error && <p role="alert" className="mb-3 text-sm text-red-300">Could not load the page counts: {error}</p>}
          <div className="grid gap-4 sm:grid-cols-2">
            <PageCount label="Pages parsed" count={counts?.parsed ?? null} />
            <PageCount label="Pages extracted" count={counts?.extracted ?? null} />
          </div>
        </section>
      </div>
    </main>
  );
}
