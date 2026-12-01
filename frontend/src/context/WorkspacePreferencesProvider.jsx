import { useCallback, useMemo, useState } from "react";

import WorkspacePreferencesContext from "./workspace-preferences-context";
import { buildRange } from "../utils/smeDashboard";

const THEME_KEY = "vextro_sme_theme";

// The dates, marketplace filter and theme chosen in a workspace's header.
export default function WorkspacePreferencesProvider({ children }) {
  const [range, setRange] = useState(() => buildRange(7));
  const [platforms, setPlatforms] = useState([]);
  const [theme, setTheme] = useState(() =>
    localStorage.getItem(THEME_KEY) === "dark" ? "dark" : "light",
  );

  const toggleTheme = useCallback(() => {
    setTheme((current) => {
      const next = current === "dark" ? "light" : "dark";
      localStorage.setItem(THEME_KEY, next);
      return next;
    });
  }, []);

  const togglePlatform = useCallback((code) => {
    setPlatforms((current) =>
      current.includes(code)
        ? current.filter((item) => item !== code)
        : [...current, code],
    );
  }, []);

  const value = useMemo(
    () => ({
      range,
      setRange,
      platforms,
      togglePlatform,
      theme,
      toggleTheme,
    }),
    [range, platforms, togglePlatform, theme, toggleTheme],
  );

  return (
    <WorkspacePreferencesContext.Provider value={value}>
      {children}
    </WorkspacePreferencesContext.Provider>
  );
}
