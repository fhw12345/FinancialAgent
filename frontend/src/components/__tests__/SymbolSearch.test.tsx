import "@testing-library/jest-dom/vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SymbolSearch } from "../SymbolSearch";
import { marketService } from "../../services/market";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: "zh-CN" },
  }),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("SymbolSearch live autocomplete & selection state", () => {
  it("opens dropdown automatically, shows unconfirmed vs confirmed state, and supports clearing", async () => {
    const searchSpy = vi.spyOn(marketService, "searchSymbols").mockResolvedValue({
      query: "NV",
      results: [
        {
          symbol: "NVDA",
          name: "NVIDIA Corporation",
          exchange: "NMS",
          type: "EQUITY",
          match_type: "fuzzy",
          confidence: 0.9,
        },
        {
          symbol: "NVO",
          name: "Novo Nordisk A/S",
          exchange: "NYQ",
          type: "EQUITY",
          match_type: "fuzzy",
          confidence: 0.5,
        },
      ],
    });
    const onSelect = vi.fn();
    const onClear = vi.fn();

    render(<SymbolSearch onSymbolSelect={onSelect} onClear={onClear} />);

    const input = screen.getByTestId("symbol-search-input");
    fireEvent.change(input, { target: { value: "NV" } });

    await waitFor(
      () => {
        expect(searchSpy).toHaveBeenCalledWith("NV");
        expect(screen.getByTestId("symbol-search-dropdown")).toBeInTheDocument();
      },
      { timeout: 1500 },
    );

    // Before clicking an option: explicitly unconfirmed
    expect(input).toHaveAttribute("data-selected", "false");
    expect(screen.getByTestId("symbol-unconfirmed-badge")).toBeInTheDocument();

    // After clicking NVDA: confirmed badge, green checkmark, full company name retained
    fireEvent.click(screen.getByTestId("symbol-option-NVDA"));
    expect(onSelect).toHaveBeenCalledWith("NVDA", "NVIDIA Corporation");
    expect(input).toHaveAttribute("data-selected", "true");
    expect(input).toHaveValue("NVDA · NVIDIA Corporation");
    expect(screen.getByTestId("symbol-selected-badge")).toBeInTheDocument();
    expect(screen.getByTestId("symbol-selected-check")).toBeInTheDocument();

    // Clicking clear button resets selection and notifies parent
    fireEvent.click(screen.getByTestId("symbol-clear-button"));
    expect(onClear).toHaveBeenCalled();
    expect(input).toHaveAttribute("data-selected", "false");
    expect(input).toHaveValue("");
  });
});
