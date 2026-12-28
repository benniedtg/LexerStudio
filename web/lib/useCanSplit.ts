"use client";

import { useEffect, useState } from "react";

import { getMe } from "@/lib/api";

/** Whether this deployment has a server for Split (it is offered only then); null until that is known. */
export function useCanSplit(): boolean | null {
  const [canSplit, setCanSplit] = useState<boolean | null>(null);
  useEffect(() => {
    let ignore = false;
    getMe()
      .then((me) => !ignore && setCanSplit(me.split))
      .catch(() => !ignore && setCanSplit(false));
    return () => {
      ignore = true;
    };
  }, []);
  return canSplit;
}
