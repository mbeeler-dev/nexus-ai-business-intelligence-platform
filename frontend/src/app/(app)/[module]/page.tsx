import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { Button } from "@/components/ui/button";
import { MODULES } from "@/lib/navigation";

export const dynamicParams = false;

export function generateStaticParams() {
  return MODULES.filter((m) => m.planned).map((m) => ({ module: m.slug }));
}

export async function generateMetadata({ params }: PageProps<"/[module]">): Promise<Metadata> {
  const { module: slug } = await params;
  return { title: MODULES.find((m) => m.slug === slug)?.title };
}

export default async function PlannedModule({ params }: PageProps<"/[module]">) {
  const { module: slug } = await params;
  const found = MODULES.find((m) => m.slug === slug);
  if (!found?.planned) notFound();
  const { title, icon: Icon, planned } = found;
  return (
    <div className="max-w-xl py-8">
      <Icon className="size-7 text-primary-text" aria-hidden />
      <h1 className="mt-4 text-2xl font-semibold">{title}</h1>
      <p className="mt-2 text-muted-foreground">
        This module is not built yet. It is planned for phase {planned.phase} of 6.
      </p>
      <h2 className="mt-8 text-sm font-semibold">Planned scope</h2>
      <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm text-muted-foreground">
        {planned.scope.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      <Button asChild variant="outline" className="mt-8">
        <Link href="/">Back to Command Center</Link>
      </Button>
    </div>
  );
}
