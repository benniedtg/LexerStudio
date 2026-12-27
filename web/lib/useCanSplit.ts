"use client";

import { useEffect, useState } from "react";

import { getMe } from "@/lib/api";

/** Whether this deployment has a server for Split (the Create process menu offers it only then). */
export function useCanSplit(): boolean {
  const [canSplit, setCanSplit] = useState(false);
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
