"use client";

import { Button } from "@/components/ui/button";

import { type Period, usePeriodCommit, useSelectedPeriod } from "./stats";

// C88/V98: one period choice, written to the URL as a single `?period=` param.
const OPTIONS: Array<{ value: Period; label: string }> = [
  { value: "", label: "Semua" },
  { value: "this_month", label: "Bulan ini" },
  { value: "last_month", label: "Bulan lalu" },
  { value: "this_year", label: "Tahun ini" },
  { value: "last_year", label: "Tahun lalu" },
];

export function PeriodFilter() {
  const selected = useSelectedPeriod();
  const commit = usePeriodCommit();

  return (
    <div role="group" aria-label="Filter periode" className="flex flex-wrap items-center gap-1">
      {OPTIONS.map((o) => (
        <Button
          key={o.value}
          type="button"
          size="sm"
          variant={selected === o.value ? "default" : "outline"}
          aria-pressed={selected === o.value}
          onClick={() => commit(o.value)}
        >
          {o.label}
        </Button>
      ))}
    </div>
  );
}
