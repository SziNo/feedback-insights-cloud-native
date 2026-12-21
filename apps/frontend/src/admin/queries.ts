import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { api, toQuery } from "../api/client";
import type {
  ImportJobDetail,
  ImportJobPage,
  ImportReport,
  ReprocessIn,
  ReprocessOut,
  User,
  UserCreateIn,
  UserUpdateIn,
} from "../api/types";

/** The server's default limit; the server checks it again and may differ. */
export const MAX_IMPORT_BYTES = 10 * 1024 * 1024;
export const IMPORTS_PAGE_SIZE = 20;

/** After new or re-queued items, every count on every page may be stale. */
function invalidateItems(queryClient: QueryClient): void {
  for (const key of [["feedback"], ["stats"], ["products"], ["tag-versions"]]) {
    void queryClient.invalidateQueries({ queryKey: key });
  }
}

export function useImports(page: number) {
  return useQuery({
    queryKey: ["imports", page],
    queryFn: ({ signal }) =>
      api<ImportJobPage>(
        `/imports${toQuery({ page, pageSize: IMPORTS_PAGE_SIZE })}`,
        { signal },
      ),
    placeholderData: keepPreviousData,
  });
}

export function useImportErrors(id: number, enabled: boolean) {
  return useQuery({
    queryKey: ["imports", "detail", id],
    queryFn: ({ signal }) => api<ImportJobDetail>(`/imports/${id}`, { signal }),
    enabled,
  });
}

/**
 * Sends the file itself as the body (text/csv). The dry run checks it and
 * writes nothing; the real import checks it all again.
 */
export function useImportFile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ file, dryRun }: { file: File; dryRun: boolean }) =>
      api<ImportReport>(
        `/imports${toQuery({ dryRun: dryRun || null, filename: file.name })}`,
        { method: "POST", body: file, contentType: "text/csv" },
      ),
    onSuccess: (report) => {
      if (report.dryRun) return;
      void queryClient.invalidateQueries({ queryKey: ["imports"] });
      invalidateItems(queryClient);
    },
  });
}

export function useReprocess() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ReprocessIn) =>
      api<ReprocessOut>("/reprocess", { method: "POST", json: body }),
    onSuccess: (result) => {
      if (result.confirmed) invalidateItems(queryClient);
    },
  });
}

export function useUsers() {
  return useQuery({
    queryKey: ["users"],
    queryFn: ({ signal }) => api<User[]>("/users", { signal }),
  });
}

export function useCreateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UserCreateIn) =>
      api<User>("/users", { method: "POST", json: body }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["users"] });
    },
  });
}

export function useUpdateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: UserUpdateIn & { id: number }) =>
      api<User>(`/users/${id}`, { method: "PATCH", json: body }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["users"] });
    },
  });
}

export function useResetPassword() {
  return useMutation({
    mutationFn: ({
      id,
      temporaryPassword,
    }: {
      id: number;
      temporaryPassword: string;
    }) =>
      api<undefined>(`/users/${id}/password`, {
        method: "POST",
        json: { temporaryPassword },
      }),
  });
}
