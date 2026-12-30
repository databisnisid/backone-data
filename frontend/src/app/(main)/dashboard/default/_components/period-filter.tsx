"use client";

import { ChevronDown } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

import { type Period, usePeriodCommit, useSelectedPeriod } from "./stats";

// C88/V98: one period choice, written to the URL as a single `?period=` param.
const OPTIONS: Array<{ value: Period; label: string }> = [
  { value: "", label: "Semua Periode" },
  { value: "this_month", label: "Bulan ini" },
  { value: "last_month", label: "Bulan lalu" },
  { value: "this_year", label: "Tahun ini" },
  { value: "last_year", label: "Tahun lalu" },
];

// Radix radio items need a non-empty value; map the all-time sentinel.
const ALL = "all";

export function PeriodFilter() {
  const selected = useSelectedPeriod();
  const commit = usePeriodCommit();
  const label = OPTIONS.find((o) => o.value === selected)?.label ?? OPTIONS[0].label;

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" className="w-52 justify-between font-normal">
          {label}
          <ChevronDown className="size-4 opacity-50" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        <DropdownMenuRadioGroup
          value={selected || ALL}
          onValueChange={(value) => commit(value === ALL ? "" : (value as Period))}
        >
          {OPTIONS.map((o) => (
            <DropdownMenuRadioItem key={o.value} value={o.value || ALL}>
              {o.label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
