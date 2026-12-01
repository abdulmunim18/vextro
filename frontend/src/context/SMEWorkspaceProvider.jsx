import { useCallback, useEffect, useMemo, useState } from "react";

import SMEWorkspaceContext from "./sme-workspace-context";
import { getOrganizations } from "../services/smeService";
import { getApiErrorMessage } from "../utils/apiError";
import { useWorkspacePreferences } from "./useWorkspacePreferences";

const ORGANIZATION_KEY = "vextro_sme_organization";

export default function SMEWorkspaceProvider({ children }) {
  const { range, platforms } = useWorkspacePreferences();
  const [organizations, setOrganizations] = useState([]);
  const [selectedId, setSelectedId] = useState(
    () => Number(localStorage.getItem(ORGANIZATION_KEY)) || null,
  );
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState("");

  const loadOrganizations = useCallback(async () => {
    setIsLoading(true);
    setErrorMessage("");

    try {
      const response = await getOrganizations();
      setOrganizations(Array.isArray(response?.items) ? response.items : []);
    } catch (error) {
      setErrorMessage(
        getApiErrorMessage(error, "Your businesses could not be loaded."),
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    const timeoutId = window.setTimeout(loadOrganizations, 0);
    return () => window.clearTimeout(timeoutId);
  }, [loadOrganizations]);

  const selectOrganization = useCallback((organizationId) => {
    localStorage.setItem(ORGANIZATION_KEY, String(organizationId));
    setSelectedId(organizationId);
  }, []);

  const addOrganization = useCallback(
    (organization) => {
      setOrganizations((current) => [organization, ...current]);
      selectOrganization(organization.id);
    },
    [selectOrganization],
  );

  const organization =
    organizations.find((item) => item.id === selectedId) ||
    organizations[0] ||
    null;

  const value = useMemo(
    () => ({
      organizations,
      organization,
      isLoading,
      errorMessage,
      loadOrganizations,
      selectOrganization,
      addOrganization,
      range,
      platforms,
    }),
    [
      organizations,
      organization,
      isLoading,
      errorMessage,
      loadOrganizations,
      selectOrganization,
      addOrganization,
      range,
      platforms,
    ],
  );

  return (
    <SMEWorkspaceContext.Provider value={value}>
      {children}
    </SMEWorkspaceContext.Provider>
  );
}
