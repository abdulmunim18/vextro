import { useState } from "react";

import { useAuth } from "../context/useAuth";
import {
  changePassword,
  requestPasswordReset,
  updateProfile,
} from "../services/authService";
import { getSmeErrorMessage } from "../utils/smeError";
import { SMECard } from "./SMEDashboardParts";

const NO_STATUS = { isError: false, message: "" };
const NO_PASSWORDS = { current: "", next: "", confirm: "" };

function FormStatus({ status }) {
  return (
    <p
      className={`min-h-5 text-sm ${
        status.isError ? "text-(--sme-red)" : "text-(--sme-green)"
      }`}
      role={status.isError ? "alert" : "status"}
    >
      {status.message}
    </p>
  );
}

function ProfileForm() {
  const { user, updateUser } = useAuth();
  const [fullName, setFullName] = useState(user.full_name);
  const [username, setUsername] = useState(user.username || "");
  const [isSaving, setIsSaving] = useState(false);
  const [status, setStatus] = useState(NO_STATUS);

  const nextName = fullName.trim();
  const nextUsername = username.trim().toLowerCase();
  const changes = {};
  if (nextName !== user.full_name) changes.full_name = nextName;
  if (nextUsername !== (user.username || "")) changes.username = nextUsername;

  async function handleSubmit(event) {
    event.preventDefault();
    setIsSaving(true);
    setStatus(NO_STATUS);

    try {
      const updatedUser = await updateProfile(changes);
      updateUser(updatedUser);
      setFullName(updatedUser.full_name);
      setUsername(updatedUser.username || "");
      setStatus({ isError: false, message: "Your profile was saved." });
    } catch (error) {
      setStatus({
        isError: true,
        message: getSmeErrorMessage(error, "Your profile was not saved."),
      });
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <form className="grid gap-4" onSubmit={handleSubmit}>
      <label className="text-sm font-medium">
        Name
        <input
          autoComplete="name"
          className="sme-field mt-1.5"
          maxLength={120}
          minLength={2}
          onChange={(event) => setFullName(event.target.value)}
          required
          type="text"
          value={fullName}
        />
      </label>
      <label className="text-sm font-medium">
        Username{" "}
        <span className="font-normal text-(--sme-muted)">(optional)</span>
        <input
          autoCapitalize="none"
          autoComplete="off"
          className="sme-field mt-1.5"
          maxLength={30}
          onChange={(event) => setUsername(event.target.value)}
          spellCheck={false}
          type="text"
          value={username}
        />
        <span className="mt-1.5 block text-xs font-normal leading-5 text-(--sme-muted)">
          3 to 30 letters, numbers, dots or underscores, starting with a
          letter. You still sign in with {user.email}.
        </span>
      </label>
      <FormStatus status={status} />
      <button
        className="sme-primary-button min-h-11 px-5 text-sm"
        disabled={isSaving || Object.keys(changes).length === 0}
        type="submit"
      >
        {isSaving ? "Saving..." : "Save profile"}
      </button>
    </form>
  );
}

function PasswordForm() {
  const { replaceSession } = useAuth();
  const [passwords, setPasswords] = useState(NO_PASSWORDS);
  const [isSaving, setIsSaving] = useState(false);
  const [status, setStatus] = useState(NO_STATUS);

  async function handleSubmit(event) {
    event.preventDefault();

    if (passwords.next !== passwords.confirm) {
      setStatus({ isError: true, message: "The new passwords do not match." });
      return;
    }

    setIsSaving(true);
    setStatus(NO_STATUS);

    try {
      replaceSession(await changePassword(passwords.current, passwords.next));
      setPasswords(NO_PASSWORDS);
      setStatus({
        isError: false,
        message:
          "Your password was changed. Other devices are signed out when their current access ends, usually within 30 minutes.",
      });
    } catch (error) {
      setStatus({
        isError: true,
        message: getSmeErrorMessage(error, "Your password was not changed."),
      });
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <form className="grid gap-4" onSubmit={handleSubmit}>
      {[
        ["current", "Current password", "current-password"],
        ["next", "New password", "new-password"],
        ["confirm", "Repeat new password", "new-password"],
      ].map(([key, label, autoComplete]) => (
        <label className="text-sm font-medium" key={key}>
          {label}
          <input
            autoComplete={autoComplete}
            className="sme-field mt-1.5"
            maxLength={128}
            minLength={key === "current" ? undefined : 8}
            onChange={(event) =>
              setPasswords({ ...passwords, [key]: event.target.value })
            }
            required
            type="password"
            value={passwords[key]}
          />
        </label>
      ))}
      <FormStatus status={status} />
      <button
        className="sme-primary-button min-h-11 px-5 text-sm"
        disabled={isSaving}
        type="submit"
      >
        {isSaving ? "Changing password..." : "Change password"}
      </button>
    </form>
  );
}

function CreatePassword() {
  const { user } = useAuth();
  const [isSending, setIsSending] = useState(false);
  const [status, setStatus] = useState(NO_STATUS);

  async function handleClick() {
    setIsSending(true);
    setStatus(NO_STATUS);

    try {
      await requestPasswordReset(user.email);
      setStatus({
        isError: false,
        message: `If email is set up on this server, a link is on its way to ${user.email}.`,
      });
    } catch (error) {
      setStatus({
        isError: true,
        message: getSmeErrorMessage(error, "The email was not sent."),
      });
    } finally {
      setIsSending(false);
    }
  }

  return (
    <div className="grid gap-4">
      <p className="text-sm leading-6 text-(--sme-muted)">
        You sign in with Google, so this account has no password yet. We can
        email you a link to create one.
      </p>
      <FormStatus status={status} />
      <button
        className="sme-primary-button min-h-11 px-5 text-sm"
        disabled={isSending}
        onClick={handleClick}
        type="button"
      >
        {isSending ? "Sending..." : "Email me a link"}
      </button>
    </div>
  );
}

export default function SMEAccountSettings() {
  const { user } = useAuth();

  return (
    <div className="mb-5 grid items-start gap-5 xl:grid-cols-2">
      <SMECard title="Profile">
        <ProfileForm />
      </SMECard>
      <SMECard title="Password">
        {user.has_password === false ? <CreatePassword /> : <PasswordForm />}
      </SMECard>
    </div>
  );
}
