import "@testing-library/jest-dom/vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AddTransactionModal } from "../AddTransactionModal";
vi.mock("../../SymbolSearch", () => ({
  SymbolSearch: ({
    onSymbolSelect,
  }: {
    onSymbolSelect: (symbol: string) => void;
  }) => (
    <button type="button" onClick={() => onSymbolSelect("AAPL")}>
      Choose AAPL
    </button>
  ),
}));
afterEach(cleanup);
it("manual quantity/price changes actually auto-calculate a submittable amount", async () => {
  const submit = vi.fn();
  render(<AddTransactionModal open onClose={vi.fn()} onSubmit={submit} />);
  fireEvent.click(screen.getByRole("button", { name: "Choose AAPL" }));
  fireEvent.change(screen.getByLabelText("Quantity"), {
    target: { value: "2" },
  });
  fireEvent.change(screen.getByLabelText("Execution Price ($)"), {
    target: { value: "100" },
  });
  expect(screen.getByLabelText("Total Amount ($)")).toHaveValue(200);
  fireEvent.click(
    screen.getByRole("button", { name: "Add Transaction" }),
  );
  await waitFor(() =>
    expect(submit).toHaveBeenCalledWith(
      expect.objectContaining({
        symbol: "AAPL",
        quantity: 2,
        price: 100,
        total_amount: 200,
      }),
      { executedAtDirty: false },
    ),
  );
});

it("marks executedAtDirty=true only when the user explicitly edits executed_at", async () => {
  const submit = vi.fn();
  render(<AddTransactionModal open onClose={vi.fn()} onSubmit={submit} />);
  fireEvent.click(screen.getByRole("button", { name: "Choose AAPL" }));
  fireEvent.change(screen.getByLabelText("Quantity"), {
    target: { value: "1" },
  });
  fireEvent.change(screen.getByLabelText("Execution Price ($)"), {
    target: { value: "200" },
  });
  fireEvent.change(screen.getByLabelText("Executed At"), {
    target: { value: "2025-12-25T15:32:45" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Add Transaction" }),
  );
  await waitFor(() =>
    expect(submit).toHaveBeenCalledWith(
      expect.objectContaining({
        symbol: "AAPL",
        quantity: 1,
        price: 200,
        executed_at: expect.stringMatching(/^2025-12-25T15:32:45/),
      }),
      { executedAtDirty: true },
    ),
  );
});

it("blocks future executed_at timestamps inline before submission", async () => {
  const submit = vi.fn();
  render(<AddTransactionModal open onClose={vi.fn()} onSubmit={submit} />);
  fireEvent.click(screen.getByRole("button", { name: "Choose AAPL" }));
  fireEvent.change(screen.getByLabelText("Quantity"), {
    target: { value: "3" },
  });
  fireEvent.change(screen.getByLabelText("Execution Price ($)"), {
    target: { value: "110" },
  });
  fireEvent.change(screen.getByLabelText("Executed At"), {
    target: { value: "2099-12-30T14:00:00" },
  });
  expect(screen.getByTestId("tx-future-time-error")).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "Add Transaction" }),
  ).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Add Transaction" }));
  expect(submit).not.toHaveBeenCalled();
});

it("allows switching explicitly back to Now mode after touching Custom time", async () => {
  const submit = vi.fn();
  render(<AddTransactionModal open onClose={vi.fn()} onSubmit={submit} />);
  fireEvent.click(screen.getByRole("button", { name: "Choose AAPL" }));
  fireEvent.change(screen.getByLabelText("Quantity"), {
    target: { value: "2" },
  });
  fireEvent.change(screen.getByLabelText("Execution Price ($)"), {
    target: { value: "150" },
  });
  fireEvent.change(screen.getByLabelText("Executed At"), {
    target: { value: "2025-12-25T15:32:45" },
  });
  fireEvent.click(screen.getByTestId("tx-time-mode-now"));
  fireEvent.click(
    screen.getByRole("button", { name: "Add Transaction" }),
  );
  await waitFor(() =>
    expect(submit).toHaveBeenCalledWith(
      expect.objectContaining({ symbol: "AAPL", quantity: 2, price: 150 }),
      { executedAtDirty: false },
    ),
  );
});
