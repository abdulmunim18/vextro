import { getApiErrorMessage } from "./apiError";

export function getSmeErrorMessage(error, fallbackMessage) {
  const status = error?.response?.status;

  // A backend started before these screens were added does not have their
  // routes. FastAPI then answers 404 "Not Found", or 405 when the same
  // address exists for another method.
  if (
    status === 405 ||
    (status === 404 && error.response.data?.detail === "Not Found")
  ) {
    return "This needs the updated VEXTRO backend, which is not running yet.";
  }

  // Pydantic adds this prefix to its own validation messages.
  return getApiErrorMessage(error, fallbackMessage).replace(
    /^Value error, /,
    "",
  );
}
