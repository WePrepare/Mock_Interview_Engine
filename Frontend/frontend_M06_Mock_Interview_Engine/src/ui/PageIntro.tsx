import type { ReactNode } from "react";

import { PageHeader } from "@ai/core";

/** The page opening: the app's shared header, so the title and "How this works" read as on every other page
 *  (round 3, 2026-12-10: this drew its own 43 px title and the browser's own fold triangle). */
export function PageIntro({
  kicker,
  title,
  subtitle,
  how,
}: {
  kicker: string;
  title: string;
  subtitle?: string;
  /** Longer help, kept behind a "How this works" fold. */
  how?: ReactNode;
}) {
  return <PageHeader eyebrow={kicker} title={title} subtitle={subtitle} how={how} />;
}
