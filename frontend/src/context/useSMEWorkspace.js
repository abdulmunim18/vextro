import { useContext } from "react";

import SMEWorkspaceContext from "./sme-workspace-context";

export function useSMEWorkspace() {
  const context = useContext(SMEWorkspaceContext);

  if (!context) {
    throw new Error(
      "useSMEWorkspace must be used inside SMEWorkspaceProvider.",
    );
  }

  return context;
}
