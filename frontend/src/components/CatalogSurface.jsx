import "../sme-workspace.css";
import { useWorkspacePreferences } from "../context/useWorkspacePreferences";

// The product pages are public too. A workspace already sets their colors and
// spacing, so this adds VEXTRO green and a page width for other visitors.
export default function CatalogSurface({ children }) {
  const isInWorkspace = useWorkspacePreferences() !== null;

  if (isInWorkspace) return children;

  return (
    <div className="sme-workspace" data-brand="public" data-theme="light">
      <div className="mx-auto max-w-[1500px] px-4 py-7 sm:px-6 lg:px-8">
        {children}
      </div>
    </div>
  );
}
