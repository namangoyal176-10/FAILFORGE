import React from "react";
import {
  AreaChart,
  Area,
  Tooltip,
  XAxis,
  YAxis,
  ResponsiveContainer,
} from "recharts";
export default React.memo(function Latency({ samples }: { samples: number[] }) {
  return (
    <ResponsiveContainer width="100%" height={210}>
      <AreaChart
        data={samples.map((ms: number, i: number) => ({
          ms,
          i: i + 1,
        }))}
      >
        <XAxis dataKey="i" />
        <YAxis />
        <Tooltip />
        <Area dataKey="ms" stroke="#ff673d" fill="#ff673d44" dot />
      </AreaChart>
    </ResponsiveContainer>
  );
});
