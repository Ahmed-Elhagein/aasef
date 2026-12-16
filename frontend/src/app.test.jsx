// Integration test: real API (VITE_API_URL) + the real React app rendered in jsdom.
import { describe, it, expect } from "vitest";
import { render, screen, fireEvent, within, waitFor, cleanup } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "./auth.jsx";
import App from "./App.jsx";
import { setToken } from "./api";
import { File as NodeFile } from "node:buffer";

// jsdom's FormData/File cannot be sent by Node's native fetch (a browser has no such split), so uploads use Node's own.
const NativeFormData = (await new Response("", { headers: { "content-type": "application/x-www-form-urlencoded" } }).formData()).constructor;
globalThis.FormData = NativeFormData;

globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
const W = { timeout: 25000 };
const mount = (path) => render(<MemoryRouter initialEntries={[path]}><AuthProvider><App /></AuthProvider></MemoryRouter>);
const go = (name) => fireEvent.click(within(screen.getByRole("navigation", { name: "Main" })).getByText(name));

describe("AASEF app against the live API", () => {
  it("signs in and every screen loads real data", async () => {
    mount("/login");
    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "admin@aasef.local" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "TestPass123!" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Open alerts", {}, W)).toBeTruthy();
    expect(await screen.findByText("Capacity factor", {}, W)).toBeTruthy();

    go("Alerts");
    const first = (await screen.findAllByText(/^ALR-\d{4}$/, {}, W))[0];
    fireEvent.click(first);
    expect(await screen.findByText(/not a confirmed fault/, {}, W)).toBeTruthy();
    expect(await screen.findByText("What the healthy expectation depends on", {}, W)).toBeTruthy();
    expect(await screen.findByText("Start investigation", {}, W)).toBeTruthy();   // admin can edit
    fireEvent.click(screen.getByText("Start investigation"));
    expect(await screen.findByText("Download PDF report", {}, W)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Add a note"), { target: { value: "Checked oil level." } });
    fireEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(await screen.findByText("Checked oil level.", {}, W)).toBeTruthy();

    go("Investigations");
    expect(await screen.findByText(/deviation \(ALR-/, {}, W)).toBeTruthy();

    go("Live monitoring");
    expect(await screen.findByText("Readings from", {}, W)).toBeTruthy();                // admin sees the stream controls
    expect(await screen.findByText("Live alerts", {}, W)).toBeTruthy();

    go("Signal analysis");
    expect(await screen.findByText(/Gearbox oil temperature \(degC\)/, {}, W)).toBeTruthy();

    go("Maintenance assistant");
    fireEvent.change(await screen.findByLabelText("Your question"), { target: { value: "What to check for high gearbox oil temperature?" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByText("No approved documents are indexed", {}, W)).toBeTruthy();
    expect(await screen.findByText("Approved documents", {}, W)).toBeTruthy();
    expect(await screen.findByLabelText("Add a document", {}, W)).toBeTruthy();   // admin sees the upload control

    go("Analysis history");
    fireEvent.click(await screen.findByRole("button", { name: "Run analysis" }));
    expect(await screen.findByText("Run #1", {}, W)).toBeTruthy();

    go("Datasets and quality");
    expect(await screen.findByText("DkIT Vestas V52 10-min SCADA", {}, W)).toBeTruthy();
    expect((await screen.findAllByText(/GenTemp/, {}, W)).length).toBeGreaterThan(0);

    // CSV import wizard: upload -> mapping (auto-suggested) -> review -> import
    go("Datasets and quality");
    fireEvent.click((await screen.findAllByRole("link", { name: "Import CSV" }, W))[0]);
    const rows = ["Time;Wind Speed (m/s);Active Power [kW];Ambient temp;Comment"];
    for (let i = 0; i < 400; i++) {
      const t = new Date(Date.UTC(2014, 4, 1) + i * 6e5).toISOString().slice(0, 16).replace("T", " ");
      const ws = 6 + 3 * Math.sin(i / 30); rows.push(`${t};${ws.toFixed(2).replace(".", ",")};${(Math.max(0, (ws - 4) ** 2 * 18)).toFixed(1).replace(".", ",")};12,5;ok`);
    }
    const file = new NodeFile([rows.join("\n")], "vendor-may.csv", { type: "text/csv" });
    fireEvent.change(await screen.findByLabelText(/Drop a CSV file here/, {}, W), { target: { files: [file] } });
    expect(await screen.findByText("Match each AASEF signal to a column in your file", {}, W)).toBeTruthy();
    expect(screen.getByLabelText("Column for Wind speed").value).toBe("Wind Speed (m/s)");
    expect(screen.getByLabelText("Column for Active power").value).toBe("Active Power [kW]");
    fireEvent.change(screen.getByLabelText("Column for Ambient temperature"), { target: { value: "Ambient temp" } });
    fireEvent.click(screen.getByRole("button", { name: "Check the data" }));
    expect(await screen.findByText("Usable 10-minute records", {}, W)).toBeTruthy();
    expect((await screen.findAllByText(/Missing input/, {}, W)).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Import dataset" }));
    expect(await screen.findByText("Signal against the healthy expectation", {}, W)).toBeTruthy();
    expect(await screen.findByText(/from vendor-may\.csv/, {}, W)).toBeTruthy();

    // exports: start one from Alerts, then follow it on the Exports screen
    go("Alerts");
    fireEvent.click(await screen.findByRole("button", { name: "Export CSV" }, W));
    fireEvent.click(await screen.findByRole("link", { name: "See Exports" }, W));
    expect(await screen.findByText("Your exports", {}, W)).toBeTruthy();
    expect((await screen.findAllByText("Alerts (CSV)", {}, W)).length).toBeGreaterThan(0);
    await waitFor(() => expect(screen.getAllByRole("button", { name: "Download" }).length).toBeGreaterThan(0), W);

    go("Users and roles");
    expect(await screen.findByText("admin@aasef.local", {}, W)).toBeTruthy();

    go("Model performance");
    expect(await screen.findByText("Healthy-turbine models", {}, W)).toBeTruthy();
    expect(await screen.findByText(/fault-injection testing/, {}, W)).toBeTruthy();
    expect(await screen.findByText("How the smoothing window was chosen", {}, W)).toBeTruthy();
    expect(await screen.findByText("What each healthy-turbine model relies on", {}, W)).toBeTruthy();
  }, 240000);

  it("rejects a wrong password with a visible error", async () => {
    setToken(null); cleanup();
    mount("/login");
    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "admin@aasef.local" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong-password" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert", {}, W)).toBeTruthy();
  });
});
