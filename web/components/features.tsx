import type { ReactNode } from "react";

import type { Feature } from "@/lib/types";

/** A line icon, drawn on a 24 by 24 grid in the text's colour (shapes from Tabler Icons, MIT). */
export function Icon({ children, className = "size-5" }: { children: ReactNode; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={`shrink-0 ${className}`} fill="none" stroke="currentColor" strokeWidth="1.75"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}

export const HOME_ICON = <path d="M5 12H3l9-9 9 9h-2M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7M9 21v-6a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v6" />;

/** The four things a user can start: in the sidebar and on Home's cards. */
export const FEATURES: Record<Feature | "notebooks", { label: string; sentence: string; icon: ReactNode }> = {
  parse: {
    label: "Parse",
    sentence: "Turn any document into LLM-ready Markdown.",
    icon: <path d="M4 8V6a2 2 0 0 1 2-2h2M4 16v2a2 2 0 0 0 2 2h2M16 4h2a2 2 0 0 1 2 2v2M16 20h2a2 2 0 0 0 2-2v-2M8 12h8M8 9h6M8 15h4" />,
  },
  extract: {
    label: "Extract",
    sentence: "Get structured data out with your own schema.",
    icon: (
      <>
        <path d="M13 5h8M13 9h5M13 15h8M13 19h5" />
        <rect x="3" y="4" width="6" height="6" rx="1" />
        <rect x="3" y="14" width="6" height="6" rx="1" />
      </>
    ),
  },
  split: {
    label: "Split",
    sentence: "Cut a long file into the documents inside it.",
    icon: (
      <>
        <circle cx="6" cy="7" r="3" />
        <circle cx="6" cy="17" r="3" />
        <path d="M8.6 8.6 19 19M8.6 15.4 19 5" />
      </>
    ),
  },
  notebooks: {
    label: "Notebooks",
    sentence: "Chat with a folder of files and get cited answers.",
    icon: <path d="M6 4h11a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1M9 4v16M13 8h2M13 12h2" />,
  },
};
