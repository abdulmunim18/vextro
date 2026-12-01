import { useContext } from "react";

import ToastContext from "./toast-context";

// Returns showToast(message, { isError }).
export function useToast() {
  return useContext(ToastContext);
}
