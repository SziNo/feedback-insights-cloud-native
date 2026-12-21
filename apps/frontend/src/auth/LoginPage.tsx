import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type SubmitEvent } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router";
import { api, ApiError } from "../api/client";
import type { SessionOut } from "../api/types";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Loading } from "../ui/Loading";
import { safeNext, storeSession, useSession } from "./session";

function loginError(error: Error): string {
  if (error instanceof ApiError && error.code === "too_many_attempts") {
    const minutes = Math.max(1, Math.ceil((error.retryAfter ?? 60) / 60));
    return `Too many failed logins. Please try again in ${minutes} minute${minutes === 1 ? "" : "s"}.`;
  }
  // The backend's message is the same for a wrong name and a wrong password.
  return error.message;
}

export function LoginPage() {
  const session = useSession();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  const login = useMutation({
    mutationFn: () =>
      api<SessionOut>("/auth/login", {
        method: "POST",
        json: { username, password },
      }),
    onSuccess: (result) => {
      storeSession(queryClient, result);
      // RequireAuth sends a temporary password to the change page first.
      void navigate(next, { replace: true });
    },
  });

  if (session.isPending) return <Loading />;
  if (session.data) return <Navigate to={next} replace />;

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    login.mutate();
  }

  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <div className="w-full max-w-sm rounded-lg border border-line bg-surface p-8 shadow-sm">
        <h1 className="text-xl font-semibold">Feedback Insights</h1>
        <p className="mt-1 mb-6 text-sm text-muted">
          Sign in with the account your admin gave you.
        </p>
        <form onSubmit={submit} className="space-y-4" noValidate>
          {login.isError && (
            <Alert tone="error">{loginError(login.error)}</Alert>
          )}
          <Field
            label="Username"
            name="username"
            autoComplete="username"
            required
            value={username}
            onChange={(e) => {
              setUsername(e.target.value);
            }}
          />
          <Field
            label="Password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => {
              setPassword(e.target.value);
            }}
          />
          <Button
            type="submit"
            variant="primary"
            className="w-full"
            disabled={login.isPending || !username || !password}
          >
            {login.isPending ? "Signing in…" : "Sign in"}
          </Button>
        </form>
      </div>
    </main>
  );
}
