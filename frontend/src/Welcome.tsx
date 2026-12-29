import { ChartColumn, Table2, Calculator } from "lucide-react";
export const samples = [
  [Calculator, "Calculate a total", "What is the sum of the count column?"],
  [ChartColumn, "Visualize a trend", "Plot count by date as a line chart."],
  [
    Table2,
    "Create a workbook",
    "Group by category, sum the amount column and export the result to Excel.",
  ],
] as const;
export default function Welcome() {
  return (
    <div className="intro">
      <svg viewBox="0 0 132 62" width="132" aria-hidden="true">
        <defs>
          <linearGradient id="fade" x2="0" y2="1">
            <stop stopColor="#65c5a7" stopOpacity=".42" />
            <stop offset="1" stopColor="#65c5a7" stopOpacity="0" />
          </linearGradient>
        </defs>
        {[10, 26, 42, 58, 74, 90, 106, 122].map((x) => (
          <path
            key={x}
            d={"M" + x + " 7v50"}
            stroke="#dae6e0"
            strokeDasharray="2 4"
          />
        ))}
        <path
          d="M3 48 Q14 48 26 34 T50 32 T74 24 T98 20 T122 9 V61H3Z"
          fill="url(#fade)"
        />
        <path
          d="M3 48 Q14 48 26 34 T50 32 T74 24 T98 20 T122 9"
          stroke="#128065"
          strokeWidth="2.5"
          fill="none"
          strokeLinecap="round"
        />
        <circle cx="122" cy="9" r="8" fill="#15866a" opacity=".13" />
        <circle cx="122" cy="9" r="4" fill="#128065" />
      </svg>
      <h1>What would you like to explore?</h1>
      <p>Attach a spreadsheet and ask a question about your data.</p>
    </div>
  );
}
