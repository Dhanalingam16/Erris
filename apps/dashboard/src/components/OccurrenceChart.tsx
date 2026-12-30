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
        <div className="mt-4 flex h-44 items-center justify-center rounded-md border border-dashed border-[#EAEAEA] bg-[#FAFAFA] text-xs text-[#737373]">
          No event activity recorded yet.
        </div>
      ) : (
        <div className="mt-4 h-48 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 4, right: 8, left: -16, bottom: 0 }}>
              <CartesianGrid stroke="#EAEAEA" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 11, fill: "#737373" }}
                axisLine={{ stroke: "#EAEAEA" }}
                tickLine={false}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fontSize: 11, fill: "#737373" }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                cursor={{ fill: "rgba(99, 91, 255, 0.06)" }}
                contentStyle={{
                  backgroundColor: "#FFFFFF",
                  borderColor: "#EAEAEA",
                  borderRadius: "6px",
                  fontSize: "12px",
                  color: "#171717",
                  boxShadow: "0 2px 8px rgba(0,0,0,0.06)",
                }}
              />
              <Bar dataKey="count" fill="#635BFF" radius={[2, 2, 0, 0]} maxBarSize={32} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}
