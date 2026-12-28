"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, Suspense, useEffect, useState } from "react";

import { FEATURES, HOME_ICON, Icon } from "@/components/features";
import { toggleSidebar } from "@/lib/sidebar";
import { useCanSplit } from "@/lib/useCanSplit";

const ORDER = ["parse", "extract", "notebooks", "split"] as const;
const itemClass = "flex h-9 items-center gap-3 rounded-lg px-2.5 text-sm font-medium md:closed:px-2";
const iconButton = "grid size-9 shrink-0 place-items-center rounded-lg text-ink-muted hover:bg-shade hover:text-ink";

/** The page a path belongs to: a document's page is Parse's, a history its feature's. */
const sectionOf = (pathname: string) => (pathname.startsWith("/documents/") ? "/parse" : `/${pathname.split("/")[1]}`);

/** Studio's navigation, at the left of every page: names and icons, or icons only. On a phone it is a thin bar with a
 *  button that opens it over the page. */
export function Sidebar() {
  const [over, setOver] = useState(false); // on a phone: open over the page
  const close = () => setOver(false);
  useEffect(() => {
    if (!over) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOver(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [over]);

  return (
    <>
      <div className="flex h-12 shrink-0 items-center gap-1 border-b border-edge bg-panel px-2 md:hidden">
        <button type="button" aria-label="Open the menu" aria-expanded={over} onClick={() => setOver(true)} className={iconButton}>
          <Icon><path d="M4 6h16M4 12h16M4 18h16" /></Icon>
        </button>
        <Brand />
      </div>
      {over && <div className="fixed inset-0 z-40 bg-surface/70 md:hidden" onClick={close} />}
      <aside
        className={`w-60 shrink-0 flex-col border-r border-edge bg-panel p-2 md:static md:flex md:w-52 md:closed:w-[3.25rem] ${
          over ? "fixed inset-y-0 left-0 z-50 flex" : "hidden"
        }`}
      >
        <div className="mb-3 flex items-center justify-between md:closed:flex-col md:closed:gap-1">
          <Brand onClick={close} />
          <button type="button" aria-label="Toggle the sidebar" title="Toggle the sidebar" onClick={toggleSidebar} className={`${iconButton} max-md:hidden`}>
            <Icon><path d="M6 4h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M9 4v16" /></Icon>
          </button>
          <button type="button" aria-label="Close the menu" onClick={close} className={`${iconButton} md:hidden`}>
            <Icon><path d="M18 6 6 18M6 6l12 12" /></Icon>
          </button>
        </div>
        {/* A page with an id in its path is prerendered before the path is known: nothing is marked then. */}
        <Suspense fallback={<Links section={null} />}>
          <CurrentLinks onNavigate={close} />
        </Suspense>
      </aside>
    </>
  );
}

function Brand({ onClick }: { onClick?: () => void }) {
  return (
    <Link href="/" onClick={onClick} aria-label="Lexer Studio" className="flex h-9 items-center gap-2 rounded-lg px-1 font-semibold tracking-tight">
      <span className="rounded-md bg-accent px-1.5 py-0.5 font-mono text-xs text-on-accent">[L]</span>
      <span className="md:closed:hidden">
        Lexer <span className="font-normal text-ink-muted">Studio</span>
      </span>
    </Link>
  );
}

function CurrentLinks({ onNavigate }: { onNavigate: () => void }) {
  return <Links section={sectionOf(usePathname())} onNavigate={onNavigate} />;
}

function Links({ section, onNavigate }: { section: string | null; onNavigate?: () => void }) {
  const canSplit = useCanSplit();
  const link = (href: string, label: string, icon: ReactNode) => (
    <Link key={href} href={href} title={label} onClick={onNavigate} aria-current={href === section ? "page" : undefined}
      className={`${itemClass} ${href === section ? "bg-accent/15 text-accent" : "text-ink-muted hover:bg-shade hover:text-ink"}`}>
      <Icon>{icon}</Icon>
      <span className="md:closed:sr-only">{label}</span>
    </Link>
  );
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      {link("/", "Home", HOME_ICON)}
      {ORDER.map((key) =>
        key === "split" && canSplit === false ? (
          <span key={key} title="Split: coming soon" className={`${itemClass} text-ink-muted/60`}>
            <Icon>{FEATURES.split.icon}</Icon>
            <span className="md:closed:sr-only">
              Split <span className="ml-1 text-xs font-normal">coming soon</span>
            </span>
          </span>
        ) : (
          link(`/${key}`, FEATURES[key].label, FEATURES[key].icon)
        ),
      )}
    </nav>
  );
}
