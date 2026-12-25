/**
 * ChartHeader Component
 *
 * Handles the display of the chart symbol, date selection status,
 * and provides controls for timezone and time interval.
 */

import React from "react";
import { TimeInterval } from "../../services/market";

type SupportedTimezone =
  "US/Eastern" | "UTC" | "Asia/Shanghai" | "Europe/London" | "Asia/Tokyo";

const TIMEZONE_OPTIONS: { value: SupportedTimezone; label: string }[] = [
  { value: "US/Eastern", label: "US Eastern (Market Time)" },
  { value: "UTC", label: "UTC" },
  { value: "Asia/Shanghai", label: "Asia/Shanghai (UTC+8)" },
  { value: "Europe/London", label: "Europe/London" },
  { value: "Asia/Tokyo", label: "Asia/Tokyo" },
];

const INTERVAL_BUTTONS: { key: TimeInterval; label: string; period: string }[] =
  [
    { key: "1m", label: "1MIN", period: "1d" },
    { key: "1d", label: "1D", period: "6mo" },
    { key: "1w", label: "1W", period: "1y" },
    { key: "1mo", label: "1M", period: "2y" },
  ];

interface ChartHeaderProps {
  symbol: string;
  interval: TimeInterval;
  selectedTimezone: SupportedTimezone;
  onIntervalChange?: (interval: TimeInterval) => void;
  onTimezoneChange: (timezone: SupportedTimezone) => void;
}

export const ChartHeader: React.FC<ChartHeaderProps> = ({
  symbol,
  interval,
  selectedTimezone,
  onIntervalChange,
  onTimezoneChange,
}) => {
  return (
    <div className="mb-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h3 className="text-lg font-semibold truncate">{symbol}</h3>
          </div>
        </div>

        <div className="flex flex-wrap gap-2 items-center max-w-full">
          <select
            value={selectedTimezone}
            onChange={(e) =>
              onTimezoneChange(e.target.value as SupportedTimezone)
            }
            className="text-xs border border-gray-300 rounded px-2 py-1 bg-white max-w-full sm:min-w-[140px]"
          >
            {TIMEZONE_OPTIONS.map(({ value, label }) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>

          <div className="flex gap-1 bg-gray-100 rounded-md p-1 flex-shrink-0">
            {INTERVAL_BUTTONS.map(({ key, label }) => (
              <button
                key={key}
                onClick={() => onIntervalChange?.(key)}
                data-testid={`chart-interval-${key}`}
                className={`px-2.5 sm:px-3 py-1 text-xs sm:text-sm rounded transition-colors ${
                  interval === key
                    ? "bg-blue-500 text-white"
                    : "text-gray-600 hover:bg-gray-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
