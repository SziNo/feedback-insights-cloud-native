import { useState } from "react";
import { ApiError } from "../api/client";
import type { Role, User } from "../api/types";
import { useSession } from "../auth/session";
import { Alert } from "../ui/Alert";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { Field } from "../ui/Field";
import { formatDateTime } from "../ui/format";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { RoleBadge } from "../ui/RoleBadge";
import { Select } from "../ui/Select";
import {
  useCreateUser,
  useResetPassword,
  useUpdateUser,
  useUsers,
} from "./queries";

const ROLE_OPTIONS = [
  { value: "analyst", label: "Analyst" },
  { value: "admin", label: "Admin" },
] as const;

function message(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

type Pending =
  | { kind: "role"; user: User; role: Role }
  | { kind: "active"; user: User; isActive: boolean }
  | { kind: "password"; user: User };

function NewUserForm() {
  const create = useCreateUser();
  const [username, setUsername] = useState("");
  const [role, setRole] = useState<Role>("analyst");
  const [password, setPassword] = useState("");
  const [created, setCreated] = useState<string | null>(null);

  return (
    <Card title="New user">
      <form
        className="flex flex-wrap items-start gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          setCreated(null);
          create.mutate(
            { username, role, temporaryPassword: password },
            {
              onSuccess: (user) => {
                setCreated(user.username);
                setUsername("");
                setPassword("");
              },
            },
          );
        }}
      >
        <Field
          label="Username"
          className="w-48"
          autoComplete="off"
          required
          value={username}
          onChange={(e) => {
            setUsername(e.target.value);
          }}
        />
        <Select
          label="Role"
          className="w-36"
          options={ROLE_OPTIONS}
          value={role}
          onChange={(e) => {
            setRole(e.target.value as Role);
          }}
        />
        <Field
          label="Temporary password"
          hint="They must change it at the first login."
          className="w-60"
          type="password"
          autoComplete="new-password"
          required
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
          }}
        />
        <Button
          type="submit"
          variant="primary"
          className="mt-6"
          disabled={create.isPending}
        >
          Create
        </Button>
      </form>
      {create.isError && (
        <Alert tone="error" className="mt-3">
          {message(create.error, "The user could not be created.")}
        </Alert>
      )}
      {created && (
        <Alert tone="success" className="mt-3">
          {created} can log in now with the temporary password.
        </Alert>
      )}
    </Card>
  );
}

function StatusBadges({ user }: { user: User }) {
  const locked =
    user.lockedUntil !== null && new Date(user.lockedUntil) > new Date();
  return (
    <span className="flex flex-wrap gap-1">
      {user.isActive ? (
        <Badge tone="positive">Active</Badge>
      ) : (
        <Badge tone="negative">Disabled</Badge>
      )}
      {user.mustChangePassword && (
        <Badge tone="warning">Temporary password</Badge>
      )}
      {locked && <Badge tone="warning">Locked for now</Badge>}
    </span>
  );
}

export function UsersPage() {
  const session = useSession();
  const me = session.data?.user.id;
  const users = useUsers();
  const update = useUpdateUser();
  const reset = useResetPassword();
  const [pending, setPending] = useState<Pending | null>(null);
  const [temporary, setTemporary] = useState("");
  const [done, setDone] = useState<string | null>(null);

  const ask = (p: Pending) => {
    update.reset();
    reset.reset();
    setDone(null);
    setTemporary("");
    setPending(p);
  };
  const close = () => {
    setPending(null);
  };
  const confirm = () => {
    if (!pending) return;
    const name = pending.user.username;
    if (pending.kind === "password") {
      reset.mutate(
        { id: pending.user.id, temporaryPassword: temporary },
        {
          onSuccess: () => {
            setDone(
              `${name} has a new temporary password and must change it at the next login.`,
            );
            close();
          },
        },
      );
      return;
    }
    const body =
      pending.kind === "role"
        ? { id: pending.user.id, role: pending.role }
        : { id: pending.user.id, isActive: pending.isActive };
    update.mutate(body, {
      onSuccess: (user) => {
        setDone(
          pending.kind === "role"
            ? `${name} is now ${user.role === "admin" ? "an admin" : "an analyst"}.`
            : `${name} is ${user.isActive ? "enabled" : "disabled"}.`,
        );
        close();
      },
    });
  };
  const error = update.error ?? reset.error;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Users"
        description="Analysts read, search, export and correct the feedback; admins also import, reprocess and manage the users."
      />
      <NewUserForm />
      {done && <Alert tone="success">{done}</Alert>}
      {error && !pending && (
        <Alert tone="error">{message(error, "The change failed.")}</Alert>
      )}
      <Card title="All users">
        {users.isPending && <Loading />}
        {users.isError && (
          <Alert tone="error">
            {message(users.error, "The users could not be loaded.")}
          </Alert>
        )}
        {users.data && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">All users</caption>
              <thead className="text-xs text-muted">
                <tr>
                  <th scope="col" className="py-1 font-medium">
                    User
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Role
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Status
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Last login
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {users.data.map((user) => {
                  const self = user.id === me;
                  return (
                    <tr
                      key={user.id}
                      className="border-t border-line align-top"
                    >
                      <th scope="row" className="py-2 font-medium">
                        {user.username}
                        {self && (
                          <span className="ml-1 font-normal text-muted">
                            (you)
                          </span>
                        )}
                      </th>
                      <td className="py-2">
                        <RoleBadge role={user.role} />
                      </td>
                      <td className="py-2">
                        <StatusBadges user={user} />
                      </td>
                      <td className="py-2 text-muted">
                        {user.lastLoginAt
                          ? formatDateTime(user.lastLoginAt)
                          : "Never"}
                      </td>
                      <td className="py-2">
                        {/* Nobody demotes or disables themselves: the
                            server refuses it, so the buttons are not offered. */}
                        <div className="flex flex-wrap justify-end gap-1">
                          {!self && (
                            <Button
                              size="sm"
                              aria-label={`Change ${user.username}'s role to ${user.role === "admin" ? "analyst" : "admin"}`}
                              onClick={() => {
                                ask({
                                  kind: "role",
                                  user,
                                  role:
                                    user.role === "admin" ? "analyst" : "admin",
                                });
                              }}
                            >
                              Make {user.role === "admin" ? "analyst" : "admin"}
                            </Button>
                          )}
                          {!self && (
                            <Button
                              size="sm"
                              aria-label={`${user.isActive ? "Disable" : "Enable"} ${user.username}`}
                              onClick={() => {
                                ask({
                                  kind: "active",
                                  user,
                                  isActive: !user.isActive,
                                });
                              }}
                            >
                              {user.isActive ? "Disable" : "Enable"}
                            </Button>
                          )}
                          <Button
                            size="sm"
                            aria-label={`Reset ${user.username}'s password`}
                            onClick={() => {
                              ask({ kind: "password", user });
                            }}
                          >
                            Reset password
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <ConfirmDialog
        open={pending !== null}
        title={
          pending?.kind === "password"
            ? `Reset ${pending.user.username}'s password?`
            : pending?.kind === "role"
              ? `Make ${pending.user.username} ${pending.role === "admin" ? "an admin" : "an analyst"}?`
              : pending?.kind === "active"
                ? `${pending.isActive ? "Enable" : "Disable"} ${pending.user.username}?`
                : ""
        }
        confirmLabel={
          pending?.kind === "password"
            ? "Set the temporary password"
            : pending?.kind === "active" && !pending.isActive
              ? "Disable"
              : "Confirm"
        }
        confirmVariant={
          pending?.kind === "active" && !pending.isActive ? "danger" : "primary"
        }
        busy={update.isPending || reset.isPending}
        onConfirm={confirm}
        onCancel={close}
      >
        {pending?.kind === "password" && (
          <Field
            label="Temporary password"
            hint="Tell it to them; they must change it at the next login."
            type="password"
            autoComplete="new-password"
            value={temporary}
            onChange={(e) => {
              setTemporary(e.target.value);
            }}
          />
        )}
        {pending?.kind === "active" && !pending.isActive && (
          <p>They are logged out at once and cannot log in until enabled.</p>
        )}
        {pending?.kind === "role" && pending.role === "admin" && (
          <p>Admins can import, reprocess and manage every user.</p>
        )}
        {pending?.kind === "role" && pending.role === "analyst" && (
          <p>They lose the admin pages at their next request.</p>
        )}
        {pending?.kind === "active" && pending.isActive && (
          <p>They can log in again with their password.</p>
        )}
        {error && pending && (
          <Alert tone="error">{message(error, "The change failed.")}</Alert>
        )}
      </ConfirmDialog>
    </div>
  );
}
