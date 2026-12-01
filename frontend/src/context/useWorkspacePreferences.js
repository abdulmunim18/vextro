import { useContext } from "react";

import WorkspacePreferencesContext from "./workspace-preferences-context";

// Null outside a workspace: the product pages are also public.
export function useWorkspacePreferences() {
  return useContext(WorkspacePreferencesContext);
}
