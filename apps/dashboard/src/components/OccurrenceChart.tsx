"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card, SectionHeader } from "@/components/ui/Surface";

export interface ChartPoint {
  label: string;
  count: number;
}

export function OccurrenceChart({
  data,
  title,
  description,
}: {
  data: ChartPoint[];
  title: string;
  description?: string;
}) {
  return (
    <Card className="p-4">
      <SectionHeader title={title} description={description} />
      {data.length === 0 ? (
        <div className="mt-4 flex h-44 items-center justify-center rounded-md border border-dashed border-[#272D38] bg-[#0B0D12]/50 text-xs text-[#71717A]">
          No event activity recorded yet.
        </div>
      ) : (
        <div className="mt-4 h-48 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 4, right: 8, left: -16, bottom: 0 }}>
              <CartesianGrid stroke="#272D38" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 11, fill: "#71717A" }}
                axisLine={{ stroke: "#272D38" }}
                tickLine={false}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fontSize: 11, fill: "#71717A" }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                cursor={{ fill: "rgba(139, 92, 246, 0.08)" }}
                contentStyle={{
                  backgroundColor: "#202631",
                  borderColor: "#272D38",
                  borderRadius: "6px",
                  fontSize: "12px",
                  color: "#F4F4F5",
                }}
              />
              <Bar dataKey="count" fill="#8B5CF6" radius={[3, 3, 0, 0]} maxBarSize={36} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}
