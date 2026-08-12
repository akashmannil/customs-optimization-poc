import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { api, Jurisdiction } from "./api";
import { today } from "./format";

/**
 * Costing basis: which tariff schedule applies, and which edition of the rules
 * was in force.
 *
 * These are app-wide facts rather than per-screen ones. Holding them in one
 * place means no screen can show today's rates beside last year's figures, and
 * the header can state the basis once, plainly.
 *
 * This lives outside App.tsx deliberately: every view consumes it, and having
 * views import from the component that renders them would be a module cycle
 * that only works by accident of evaluation order.
 */
export interface CostingValue {
  asOf: string;
  jurisdiction: string;
  setAsOf: (d: string) => void;
  setJurisdiction: (j: string) => void;
  jurisdictions: Jurisdiction[];
  currency: string;
}

const CostingContext = createContext<CostingValue>({
  asOf: today(),
  jurisdiction: "CA",
  setAsOf: () => {},
  setJurisdiction: () => {},
  jurisdictions: [],
  currency: "CAD",
});

export const useCosting = () => useContext(CostingContext);

export function CostingProvider({
  defaultJurisdiction,
  children,
}: {
  defaultJurisdiction?: string;
  children: React.ReactNode;
}) {
  const [asOf, setAsOf] = useState<string>(today());
  const [jurisdiction, setJurisdiction] = useState<string>(defaultJurisdiction ?? "CA");
  const [jurisdictions, setJurisdictions] = useState<Jurisdiction[]>([]);

  useEffect(() => {
    api
      .jurisdictions()
      .then((j) => setJurisdictions(j.jurisdictions))
      .catch(() => {});
  }, []);

  // The backend's configured default wins until someone picks explicitly.
  useEffect(() => {
    if (defaultJurisdiction) setJurisdiction(defaultJurisdiction);
  }, [defaultJurisdiction]);

  const value = useMemo<CostingValue>(
    () => ({
      asOf,
      jurisdiction,
      setAsOf,
      setJurisdiction,
      jurisdictions,
      currency: jurisdictions.find((j) => j.iso === jurisdiction)?.currency ?? "CAD",
    }),
    [asOf, jurisdiction, jurisdictions],
  );

  return <CostingContext.Provider value={value}>{children}</CostingContext.Provider>;
}
