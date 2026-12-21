/**
 * Symbol Search Autocomplete Component
 *
 * Features:
 * - Live debounced autocomplete dropdown as you type (220ms + stale-response guard)
 * - Unmistakable visual state distinguishing "Confirmed Selected" (emerald check +
 *   symbol/company badge + clear button) vs "Typing / Unselected"
 * - Company name to symbol mapping (e.g., "Apple" → "AAPL")
 * - Keyboard navigation support (Arrow keys, Enter, Escape)
 */

import React, { useState, useEffect, useRef, useCallback } from "react";
import { useTranslation } from "react-i18next";
import {
  Search,
  Building2,
  TrendingUp,
  CheckCircle2,
  X,
} from "lucide-react";
import { marketService, SymbolSearchResult } from "../services/market";

interface SymbolSearchProps {
  onSymbolSelect: (symbol: string, name: string) => void;
  onClear?: () => void;
  placeholder?: string;
  className?: string;
  autoFocus?: boolean;
  value?: string; // Controlled component: current confirmed symbol value
  companyName?: string; // Company name for formatted display
}

interface SelectedSymbolState {
  symbol: string;
  name: string;
}

function formatSelectedLabel(symbol: string, name: string): string {
  return name ? `${symbol} · ${name}` : symbol;
}

export const SymbolSearch: React.FC<SymbolSearchProps> = ({
  onSymbolSelect,
  onClear,
  placeholder,
  className = "",
  autoFocus = false,
  value = "",
  companyName = "",
}) => {
  const { t, i18n } = useTranslation(["market", "common"]);
  const isZh = i18n.language.toLowerCase().startsWith("zh");

  const [selected, setSelected] = useState<SelectedSymbolState | null>(() =>
    value ? { symbol: value, name: companyName } : null,
  );
  const [query, setQuery] = useState(() =>
    value ? formatSelectedLabel(value, companyName) : "",
  );
  const [results, setResults] = useState<SymbolSearchResult[]>([]);
  const [isOpen, setIsOpen] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [selectedIndex, setSelectedIndex] = useState(-1);

  const searchPlaceholder = placeholder || t("market:search.placeholder");

  const inputRef = useRef<HTMLInputElement>(null);
  const resultsRef = useRef<HTMLDivElement>(null);
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const requestSeqRef = useRef(0);

  // Sync with external controlled `value` / `companyName` without clobbering a
  // company name we already resolved locally during dropdown selection.
  useEffect(() => {
    if (!value) {
      setSelected((prev) => {
        if (prev) {
          setQuery("");
        }
        return null;
      });
      return;
    }
    setSelected((prev) => {
      const resolvedName =
        companyName || (prev?.symbol === value ? prev.name : "");
      setQuery(formatSelectedLabel(value, resolvedName));
      return { symbol: value, name: resolvedName };
    });
  }, [value, companyName]);

  useEffect(() => {
    return () => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
    };
  }, []);

  const isConfirmed =
    selected !== null &&
    query.trim() === formatSelectedLabel(selected.symbol, selected.name).trim();

  const handleClearSelection = useCallback(() => {
    if (debounceTimerRef.current) {
      clearTimeout(debounceTimerRef.current);
    }
    requestSeqRef.current += 1;
    setSelected(null);
    setQuery("");
    setResults([]);
    setIsOpen(false);
    setIsLoading(false);
    setHasSearched(false);
    setSelectedIndex(-1);
    onClear?.();
    inputRef.current?.focus();
  }, [onClear]);

  const handleResultSelect = useCallback(
    (result: SymbolSearchResult) => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
      requestSeqRef.current += 1;
      const nextSelected = { symbol: result.symbol, name: result.name || "" };
      setSelected(nextSelected);
      setQuery(formatSelectedLabel(nextSelected.symbol, nextSelected.name));
      setIsOpen(false);
      setIsLoading(false);
      setHasSearched(false);
      setResults([]);
      setSelectedIndex(-1);
      onSymbolSelect(result.symbol, result.name);
    },
    [onSymbolSelect],
  );

  const runSearch = useCallback(
    async (
      rawQuery: string,
      options: { autoSelectOnReady?: boolean } = {},
    ) => {
      const trimmed = rawQuery.trim();
      if (trimmed.length < 1) {
        setResults([]);
        setIsOpen(false);
        setIsLoading(false);
        setHasSearched(false);
        return;
      }

      const seq = ++requestSeqRef.current;
      setIsLoading(true);

      try {
        const searchResults = await marketService.searchSymbols(trimmed);
        if (seq !== requestSeqRef.current) return;

        const list = searchResults.results ?? [];
        setResults(list);
        setHasSearched(true);
        setSelectedIndex(list.length > 0 ? 0 : -1);
        setIsLoading(false);

        if (options.autoSelectOnReady && list.length > 0) {
          const top = list.at(0);
          if (
            top &&
            (top.confidence === undefined ||
              top.confidence >= 0.85 ||
              list.length === 1)
          ) {
            handleResultSelect(top);
            return;
          }
        }
        setIsOpen(true);
      } catch (error) {
        if (seq !== requestSeqRef.current) return;
        console.error("Search error:", error);
        setResults([]);
        setHasSearched(true);
        setIsOpen(true);
        setIsLoading(false);
      }
    },
    [handleResultSelect],
  );

  const scheduleLiveSearch = useCallback(
    (nextQuery: string) => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
      const trimmed = nextQuery.trim();
      if (trimmed.length < 1) {
        requestSeqRef.current += 1;
        setResults([]);
        setIsOpen(false);
        setIsLoading(false);
        setHasSearched(false);
        return;
      }
      setIsLoading(true);
      debounceTimerRef.current = setTimeout(() => {
        void runSearch(trimmed, { autoSelectOnReady: false });
      }, 220);
    },
    [runSearch],
  );

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const newQuery = e.target.value;
    setQuery(newQuery);
    setHasSearched(false);
    // Editing text invalidates any prior confirmed selection so the user always
    // knows they must pick from the dropdown again.
    if (selected !== null) {
      setSelected(null);
      onClear?.();
    }
    scheduleLiveSearch(newQuery);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    switch (e.key) {
      case "ArrowDown":
        if (!isOpen || results.length === 0) return;
        e.preventDefault();
        setSelectedIndex((prev) => (prev < results.length - 1 ? prev + 1 : 0));
        break;
      case "ArrowUp":
        if (!isOpen || results.length === 0) return;
        e.preventDefault();
        setSelectedIndex((prev) => (prev > 0 ? prev - 1 : results.length - 1));
        break;
      case "Enter":
        e.preventDefault();
        if (isConfirmed) return;
        if (results.length > 0) {
          const targetIdx =
            selectedIndex >= 0 && selectedIndex < results.length
              ? selectedIndex
              : 0;
          const selectedResult = results.at(targetIdx);
          if (selectedResult) {
            handleResultSelect(selectedResult);
            return;
          }
        }
        if (query.trim().length >= 1) {
          if (debounceTimerRef.current) {
            clearTimeout(debounceTimerRef.current);
          }
          void runSearch(query, { autoSelectOnReady: true });
        }
        break;
      case "Escape":
        if (isOpen) {
          e.stopPropagation();
          setIsOpen(false);
          setSelectedIndex(-1);
        } else {
          inputRef.current?.blur();
        }
        break;
    }
  };

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        resultsRef.current &&
        !resultsRef.current.contains(event.target as Node) &&
        inputRef.current &&
        !inputRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false);
        setSelectedIndex(-1);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  useEffect(() => {
    if (autoFocus && inputRef.current) {
      inputRef.current.focus();
    }
  }, [autoFocus]);

  return (
    <div className={`relative ${className}`}>
      {/* Search Input */}
      <div className="relative">
        <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
          {isConfirmed ? (
            <CheckCircle2
              data-testid="symbol-selected-check"
              className="h-4 w-4 text-emerald-600"
            />
          ) : (
            <Search className="h-4 w-4 text-slate-400" />
          )}
        </div>
        <input
          data-testid="symbol-search-input"
          data-selected={isConfirmed ? "true" : "false"}
          ref={inputRef}
          type="text"
          value={query}
          onChange={handleInputChange}
          onKeyDown={handleKeyDown}
          onFocus={() => {
            if (isConfirmed) return;
            if (results.length > 0) {
              setIsOpen(true);
            } else if (query.trim().length >= 1) {
              scheduleLiveSearch(query);
            }
          }}
          placeholder={searchPlaceholder}
          className={`block w-full pl-9 pr-24 py-2.5 rounded-lg text-sm transition-colors focus:outline-none ${
            isConfirmed
              ? "bg-emerald-50/60 border border-emerald-500 text-slate-950 font-semibold focus:ring-2 focus:ring-emerald-500/20"
              : "bg-white border border-slate-300 text-slate-900 placeholder-slate-400 focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
          }`}
          autoComplete="off"
        />

        {/* Right-side Status / Clear / Spinner */}
        <div className="absolute inset-y-0 right-0 pr-2 flex items-center gap-1.5">
          {isLoading && (
            <div className="animate-spin rounded-full h-4 w-4 border-2 border-slate-300 border-t-slate-900 mr-1" />
          )}

          {!isLoading && isConfirmed && (
            <>
              <span
                data-testid="symbol-selected-badge"
                className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-semibold bg-emerald-600 text-white"
              >
                {isZh ? "已选" : "Selected"}
              </span>
              <button
                type="button"
                data-testid="symbol-clear-button"
                onClick={handleClearSelection}
                className="p-1 rounded-md text-slate-400 hover:text-slate-700 hover:bg-emerald-100/80 transition-colors"
                title={isZh ? "清除并重选标的" : "Clear selection"}
                aria-label={isZh ? "清除已选标的" : "Clear selection"}
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </>
          )}

          {!isLoading && !isConfirmed && query.trim().length > 0 && (
            <span
              data-testid="symbol-unconfirmed-badge"
              className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-amber-100 text-amber-800 border border-amber-200"
            >
              {isZh ? "待选择" : "Select"}
            </span>
          )}
        </div>
      </div>

      {/* Explicit guidance when user typed text but hasn't picked an item yet */}
      {!isConfirmed && !isLoading && query.trim().length > 0 && !isOpen && (
        <p className="mt-1 text-[11px] text-amber-700">
          {isZh
            ? "请在下拉列表中点击对应股票，出现绿色「已选」即确认。"
            : "Click a ticker from the dropdown to confirm selection."}
        </p>
      )}

      {/* Search Results Dropdown */}
      {isOpen && results.length > 0 && (
        <div
          ref={resultsRef}
          data-testid="symbol-search-dropdown"
          className="absolute z-50 w-full mt-1 bg-white border border-slate-200 rounded-lg shadow-lg max-h-64 overflow-auto"
        >
          {results.map((result, index) => (
            <button
              type="button"
              key={`${result.symbol}-${index}`}
              data-testid={`symbol-option-${result.symbol}`}
              onClick={() => handleResultSelect(result)}
              className={`w-full px-3.5 py-2.5 text-left hover:bg-slate-50 focus:bg-slate-50 focus:outline-none border-b border-slate-100 last:border-b-0 transition-colors ${
                index === selectedIndex ? "bg-slate-100/80" : ""
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-sm text-slate-950">
                      {result.symbol}
                    </span>
                    {result.exchange && (
                      <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-mono font-medium bg-slate-100 text-slate-600">
                        {result.exchange}
                      </span>
                    )}
                    {result.type && (
                      <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-slate-50 text-slate-500 border border-slate-200/70">
                        {result.type}
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500 truncate mt-0.5">
                    {result.name}
                  </p>
                </div>
                <div className="flex items-center text-slate-400 flex-shrink-0">
                  {result.type === "EQUITY" ? (
                    <TrendingUp className="h-3.5 w-3.5" />
                  ) : (
                    <Building2 className="h-3.5 w-3.5" />
                  )}
                </div>
              </div>
            </button>
          ))}
        </div>
      )}

      {/* No Results */}
      {isOpen &&
        !isLoading &&
        hasSearched &&
        query.trim().length > 0 &&
        results.length === 0 && (
          <div
            ref={resultsRef}
            className="absolute z-50 w-full mt-1 bg-white border border-slate-200 rounded-lg shadow-lg p-4"
          >
            <div className="text-center text-slate-500">
              <Search className="h-6 w-6 mx-auto mb-1.5 text-slate-300" />
              <p className="text-xs font-medium">
                {t("market:search.noResults", { query })}
              </p>
              <p className="text-[11px] text-slate-400 mt-0.5">
                {t("market:search.noResultsHint")}
              </p>
            </div>
          </div>
        )}
    </div>
  );
};
