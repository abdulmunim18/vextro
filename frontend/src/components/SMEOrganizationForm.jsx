import { useState } from "react";

import { useSMEWorkspace } from "../context/useSMEWorkspace";
import { createOrganization } from "../services/smeService";
import { getApiErrorMessage } from "../utils/apiError";

export default function SMEOrganizationForm() {
  const { addOrganization } = useSMEWorkspace();
  const [name, setName] = useState("");
  const [industry, setIndustry] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();

    if (name.trim().length < 2) {
      setErrorMessage("Business name must contain at least 2 characters.");
      return;
    }

    setIsSubmitting(true);
    setErrorMessage("");

    try {
      const organization = await createOrganization({
        name: name.trim(),
        industry: industry.trim() || null,
      });
      setName("");
      setIndustry("");
      addOrganization(organization);
    } catch (error) {
      setErrorMessage(
        getApiErrorMessage(error, "The business could not be created."),
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <form className="grid gap-4" onSubmit={handleSubmit}>
      <label className="text-sm font-medium">
        Business name
        <input
          className="sme-field mt-1.5"
          maxLength={180}
          minLength={2}
          onChange={(event) => setName(event.target.value)}
          placeholder="Example: Munim Mobile Store"
          required
          type="text"
          value={name}
        />
      </label>
      <label className="text-sm font-medium">
        Industry{" "}
        <span className="font-normal text-(--sme-muted)">(optional)</span>
        <input
          className="sme-field mt-1.5"
          maxLength={120}
          onChange={(event) => setIndustry(event.target.value)}
          placeholder="Example: Mobile Retail"
          type="text"
          value={industry}
        />
      </label>
      {errorMessage ? (
        <p className="text-sm text-(--sme-red)" role="alert">
          {errorMessage}
        </p>
      ) : null}
      <button
        className="sme-primary-button min-h-11 px-5 text-sm"
        disabled={isSubmitting}
        type="submit"
      >
        {isSubmitting ? "Creating business..." : "Create business"}
      </button>
    </form>
  );
}
