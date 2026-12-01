import { useCallback, useEffect, useState } from "react";

import { getSmeErrorMessage } from "../utils/smeError";

// Runs a request and again whenever it changes. Pass a function wrapped in
// useCallback. The previous data stays visible while the next one loads, and
// an answer that arrives after a newer request is ignored.
export function useSMERequest(request) {
  const [state, setState] = useState({
    request: null,
    data: null,
    error: "",
  });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let isCurrent = true;

    request()
      .then((data) => {
        if (isCurrent) setState({ request, data, error: "" });
      })
      .catch((error) => {
        if (isCurrent) {
          setState({
            request,
            data: null,
            error: getSmeErrorMessage(
              error,
              "This information could not be loaded.",
            ),
          });
        }
      });

    return () => {
      isCurrent = false;
    };
  }, [request, attempt]);

  const reload = useCallback(
    () => setAttempt((current) => current + 1),
    [],
  );
  const isLoading = state.request !== request;

  return {
    data: state.data,
    error: isLoading ? "" : state.error,
    isLoading,
    reload,
  };
}
