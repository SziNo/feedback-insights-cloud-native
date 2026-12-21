import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type SubmitEvent } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import type { SessionOut } from "../api/types";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Field } from "../ui/Field";
import { PageHeader } from "../ui/PageHeader";
import { storeSession, useSession } from "./session";

/**
 * Changing one's own password; required after a temporary one. The password
 * policy lives in the backend alone: its message is shown as it is, so the two
 * sides can never disagree about the rules.
 */
export function PasswordPage() {
  const session = useSession();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const required = session.data?.user.mustChangePassword ?? false;
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [done, setDone] = useState(false);
  const mismatch = confirm !== "" && confirm !== next;

  const change = useMutation({
    mutationFn: () =>
      api<SessionOut>("/auth/password", {
        method: "POST",
        json: { currentPassword: current, newPassword: next },
      }),
    onSuccess: (result) => {
      // A new session with a new CSRF token: every other browser was logged out.
      storeSession(queryClient, result);
      setCurrent("");
      setNext("");
      setConfirm("");
      if (required) void navigate("/", { replace: true });
      else setDone(true);
    },
  });

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mismatch) return;
    setDone(false);
    change.mutate();
  }

  return (
    <div className="mx-auto max-w-md">
      <PageHeader
        title="Change password"
        description={
          required
            ? "Your password is temporary. Choose your own before you continue."
            : "Every other browser where you are logged in will be logged out."
        }
      />
      <Card>
        <form onSubmit={submit} className="space-y-4" noValidate>
          {change.isError && <Alert tone="error">{change.error.message}</Alert>}
          {done && <Alert tone="success">Your password was changed.</Alert>}
          <Field
            label="Current password"
            type="password"
            autoComplete="current-password"
            required
            value={current}
            onChange={(e) => {
              setCurrent(e.target.value);
            }}
          />
          <Field
            label="New password"
            type="password"
            autoComplete="new-password"
            required
            value={next}
            onChange={(e) => {
              setNext(e.target.value);
            }}
          />
          <Field
            label="New password again"
            type="password"
            autoComplete="new-password"
            required
            value={confirm}
            error={mismatch ? "The two new passwords differ." : undefined}
            onChange={(e) => {
              setConfirm(e.target.value);
            }}
          />
          <Button
            type="submit"
            variant="primary"
            disabled={change.isPending || !current || !next || mismatch}
          >
            {change.isPending ? "Saving…" : "Change password"}
          </Button>
        </form>
      </Card>
    </div>
  );
}
