"use client";

import { CartesianGrid, Line, LineChart, XAxis, YAxis } from "recharts";

import {
  type ChartConfig,
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
} from "@/components/ui/chart";

export type UploadOverTime = {
  date: string;
  count: number;
};

const chartConfig = {
  count: {
    label: "Uploads",
    color: "var(--chart-1)",
  },
} satisfies ChartConfig;

export function UploadsChart({ uploads }: { uploads: UploadOverTime[] }) {
  if (!uploads.length) {
    return (
      <p className="text-muted-foreground py-8 text-center text-sm">
        No upload data yet.
      </p>
    );
  }

  return (
        <ChartContainer config={chartConfig} className="h-56 w-full">
      <LineChart data={uploads} accessibilityLayer>
        <CartesianGrid vertical={false} />
        <XAxis
          dataKey="date"
          tickLine={false}
          axisLine={false}
          tickMargin={8}
          minTickGap={24}
        />
        <YAxis tickLine={false} axisLine={false} tickMargin={8} allowDecimals={false} />
        <ChartTooltip content={<ChartTooltipContent indicator="line" />} />
        <Line
          dataKey="count"
          type="monotone"
          stroke="var(--color-count)"
          strokeWidth={2}
          dot={false}
        />
      </LineChart>
    </ChartContainer>
  );
}