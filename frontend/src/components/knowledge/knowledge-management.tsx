"use client";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useReducer, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { useQueryClient, type QueryKey } from "@tanstack/react-query";
import { PageHeader } from "@/components/dashboard/page-header";
import {
  Card,
  CardContent,
  FormField,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { useWorkspaces, useWorkspaceMembers } from "@/hooks/use-workspaces";
import { useAuthStore } from "@/stores/auth-store";
import { authIdentity, sameAuthIdentity } from "@/lib/auth-identity";
import { ApiError } from "@/lib/api-client";
import { knowledgeApi } from "@/lib/knowledge/knowledge-api";
import { clearKnowledgeScope, onKnowledgeClear, within } from "@/lib/knowledge/knowledge-lifecycle";
import { workspaceApi } from "@/lib/workflow/workspace-api";
import { qk } from "@/lib/query-keys";
import { ROUTES } from "@/lib/constants";
import { localizeHref } from "@/lib/active-route";
import type { WorkspaceRead } from "@/types";
import { KnowledgeBaseList } from "./knowledge-base-list";
import { KnowledgeBaseDetail } from "./knowledge-base-detail";
import { knowledgeError, useKnowledgeLease } from "./knowledge-ui";

const FRESH_ACCESS = { authorizationFresh: true } as const;

// This lives above the workspace membership and detail loading boundaries.
function useDetailScope(userId: string, workspaceId?: string, baseId?: string) {
  const [, redraw] = useReducer((value: number) => value + 1, 0);
  const revisions = useRef(new Map<string, { prefix: QueryKey; version: number }>());
  const restored = useRef(new Map<string, number>());
  const clock = useRef(0);
  const active = useRef<string | undefined>(undefined);
  const recovery = useRef<{ controller: AbortController; key: QueryKey } | null>(null);
  const key = workspaceId && baseId ? qk.knowledge.base(userId, workspaceId, baseId) : undefined;
  const scopeId = key && JSON.stringify(key);
  const identity = authIdentity();

  useLayoutEffect(() => {
    active.current = scopeId;
    return () => {
      active.current = undefined;
      recovery.current?.controller.abort();
      recovery.current = null;
    };
  }, [scopeId]);
  useLayoutEffect(
    () =>
      onKnowledgeClear((prefix) => {
        const user = qk.knowledge.user(userId);
        const detailPrefix = prefix.length === 3 || (prefix.length === 5 && prefix[3] === "base");
        if (!within(user, prefix) && !(detailPrefix && within(prefix, user))) return;
        revisions.current.set(JSON.stringify(prefix), { prefix, version: ++clock.current });
        if (recovery.current && within(recovery.current.key, prefix)) {
          recovery.current.controller.abort();
          recovery.current = null;
        }
        redraw();
      }),
    [userId],
  );

  function revision(scope: QueryKey) {
    let latest = 0;
    for (const entry of revisions.current.values()) {
      if (within(scope, entry.prefix)) latest = Math.max(latest, entry.version);
    }
    return latest;
  }

  const version = key ? revision(key) : 0;
  const cleared = Boolean(scopeId && version > (restored.current.get(scopeId) ?? 0));
  const current = () =>
    active.current === scopeId && sameAuthIdentity(identity) && (!key || revision(key) === version);
  const isOpen = () => !cleared && current();

  const reopen = async () => {
    if (!cleared || !key || !scopeId || !workspaceId || !baseId || !current() || recovery.current)
      return;
    const controller = new AbortController();
    recovery.current = { controller, key };
    const valid = () => current() && !controller.signal.aborted;
    try {
      const members = await workspaceApi.listMembers(workspaceId, {
        cache: "no-store",
        signal: controller.signal,
        identityGuard: valid,
      });
      if (
        !valid() ||
        !members.some(
          (member) =>
            member.workspace_id === workspaceId &&
            member.user_id === userId &&
            ["owner", "admin", "member"].includes(member.role),
        )
      )
        return;
      const base = await knowledgeApi.getKnowledgeBase(workspaceId, baseId, {
        userId,
        signal: controller.signal,
      });
      if (!valid() || base.id !== baseId || base.workspace_id !== workspaceId) return;
      restored.current.set(scopeId, version);
      redraw();
    } catch {
      // Leave the cleared scope closed so it can only be retried explicitly.
    } finally {
      if (recovery.current?.controller === controller) recovery.current = null;
    }
  };
  return { cleared, isOpen, reopen };
}

export function KnowledgeManagement({
  userId,
  knowledgeBaseId,
}: {
  userId: string;
  knowledgeBaseId?: string;
}) {
  const session = useAuthStore(() => {
    const identity = authIdentity();
    return identity.userId === userId ? `${identity.generation}/${identity.transitionEpoch}` : null;
  });
  if (session === null) return null;
  return (
    <KnowledgeSession
      key={`${userId}/${session}`}
      userId={userId}
      knowledgeBaseId={knowledgeBaseId}
    />
  );
}
function KnowledgeSession({
  userId,
  knowledgeBaseId,
}: {
  userId: string;
  knowledgeBaseId?: string;
}) {
  const t = useTranslations("knowledgeManagement"),
    pathname = usePathname(),
    router = useRouter(),
    search = useSearchParams();
  const requested = search.get("workspace_id");
  const query = useWorkspaces(userId, FRESH_ACCESS);
  const capture = useKnowledgeLease();
  const refetchWorkspaces = query.refetch;
  const client = useQueryClient();
  const [revoked, setRevoked] = useState<string[]>([]);
  const workspaces = (query.data ?? []).filter((workspace) => !revoked.includes(workspace.id));
  const selected =
    workspaces.find((workspace) => workspace.id === requested) ??
    (knowledgeBaseId ? undefined : workspaces[0]);
  const detail = useDetailScope(userId, selected?.id, knowledgeBaseId);
  const listHref = localizeHref(pathname, ROUTES.KNOWLEDGE);
  useEffect(() => {
    if (knowledgeBaseId || !query.isSuccess || query.isFetching || !query.isFetchedAfterMount)
      return;
    if (selected && selected.id !== requested)
      router.replace(`${listHref}?workspace_id=${encodeURIComponent(selected.id)}`);
  }, [
    knowledgeBaseId,
    query.isSuccess,
    query.isFetching,
    query.isFetchedAfterMount,
    selected,
    requested,
    listHref,
    router,
  ]);
  const accessLost = useCallback(
    (workspaceId: string) => {
      if (!capture()()) return;
      clearKnowledgeScope(client, qk.knowledge.workspace(userId, workspaceId));
      setRevoked((current) =>
        current.includes(workspaceId) ? current : [...current, workspaceId],
      );
      void refetchWorkspaces();
    },
    [client, userId, refetchWorkspaces, capture],
  );
  if (query.isError)
    return (
      <ErrorState
        title={t("errors.workspace")}
        description={knowledgeError(query.error, t)}
        cta={{ label: t("retry"), onClick: () => void query.refetch() }}
      />
    );
  if (!query.isFetchedAfterMount || query.isFetching || query.isPending)
    return <LoadingState label={t("checkingAccess")} />;
  if (knowledgeBaseId && !selected)
    return (
      <ErrorState
        title={t("scopeError")}
        description={t("errors.notFound")}
        cta={{ label: t("back"), onClick: () => router.push(listHref) }}
      />
    );
  return (
    <div className="space-y-6 pb-8">
      <PageHeader title={t("title")} description={t("description")} />
      {workspaces.length === 0 ? (
        revoked.length > 0 ? (
          <ErrorState
            title={t("accessLost")}
            description={t("scopeError")}
            cta={{
              label: t("retry"),
              onClick: () => {
                setRevoked([]);
                void query.refetch();
              },
            }}
          />
        ) : (
          <EmptyState
            title={t("noWorkspaces")}
            description={t("noWorkspacesDescription")}
            cta={{
              label: t("workflows"),
              onClick: () => router.push(localizeHref(pathname, ROUTES.WORKFLOWS)),
            }}
          />
        )
      ) : (
        <>
          <Card>
            <CardContent className="pt-6">
              <FormField label={t("workspace")} htmlFor="knowledge-workspace">
                <Select
                  value={selected?.id}
                  onValueChange={(id) =>
                    router.push(`${listHref}?workspace_id=${encodeURIComponent(id)}`)
                  }
                >
                  <SelectTrigger id="knowledge-workspace" className="sm:max-w-md">
                    <SelectValue placeholder={t("selectWorkspace")} />
                  </SelectTrigger>
                  <SelectContent>
                    {workspaces.map((workspace) => (
                      <SelectItem key={workspace.id} value={workspace.id}>
                        {workspace.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </FormField>
            </CardContent>
          </Card>
          {selected &&
            (detail.cleared ? (
              <ErrorState
                title={t("playground.scopeUnavailable")}
                description={t("scopeError")}
                cta={{ label: t("retry"), onClick: () => void detail.reopen() }}
              />
            ) : (
              <KnowledgeWorkspace
                key={`${selected.id}/${knowledgeBaseId ?? "list"}`}
                userId={userId}
                workspace={selected}
                knowledgeBaseId={knowledgeBaseId}
                pathname={pathname}
                onAccessLost={accessLost}
                isScopeOpen={detail.isOpen}
              />
            ))}
        </>
      )}
    </div>
  );
}
function KnowledgeWorkspace({
  userId,
  workspace,
  knowledgeBaseId,
  pathname,
  onAccessLost,
  isScopeOpen,
}: {
  userId: string;
  workspace: WorkspaceRead;
  knowledgeBaseId?: string;
  pathname: string;
  onAccessLost: (id: string) => void;
  isScopeOpen: () => boolean;
}) {
  const t = useTranslations("knowledgeManagement");
  const members = useWorkspaceMembers(userId, workspace.id, FRESH_ACCESS);
  const writeCheck = useRef(false);
  const readFlight = useRef<Promise<boolean> | null>(null);
  const capture = useKnowledgeLease();
  // Keep verified readers mounted during an explicit action preflight, but hide writes.
  const verified =
    members.isSuccess && members.isFetchedAfterMount && (!members.isFetching || writeCheck.current);
  const membership = verified
    ? members.data.find(
        (member) => member.user_id === userId && member.workspace_id === workspace.id,
      )
    : undefined;
  const lost =
    (members.isError &&
      members.error instanceof ApiError &&
      [403, 404].includes(members.error.status)) ||
    (verified && !membership);
  useEffect(() => {
    if (lost) onAccessLost(workspace.id);
  }, [lost, onAccessLost, workspace.id]);
  if (lost) return <ErrorState title={t("accessLost")} description={t("scopeError")} />;
  if (members.isError)
    return (
      <ErrorState
        title={t("errors.membership")}
        description={knowledgeError(members.error, t)}
        cta={{ label: t("retry"), onClick: () => void members.refetch() }}
      />
    );
  if (!verified || !membership) return <LoadingState label={t("checkingAccess")} />;
  const canWrite =
    !members.isFetching && (membership.role === "owner" || membership.role === "admin");
  const props = {
    userId,
    workspaceId: workspace.id,
    pathname,
    canWrite,
    revalidateRead: () => {
      if (!isScopeOpen()) return Promise.resolve(false);
      if (readFlight.current) return readFlight.current;
      if (writeCheck.current) return Promise.resolve(false);
      const valid = capture();
      if (!valid()) return Promise.resolve(false);
      writeCheck.current = true;
      const promise = (async () => {
        try {
          const result = await members.refetch();
          return (
            valid() &&
            isScopeOpen() &&
            result.isSuccess &&
            result.data.some(
              (member) =>
                member.user_id === userId &&
                member.workspace_id === workspace.id &&
                ["owner", "admin", "member"].includes(member.role),
            )
          );
        } finally {
          writeCheck.current = false;
          readFlight.current = null;
        }
      })();
      readFlight.current = promise;
      return promise;
    },
    revalidateWrite: async () => {
      if (!isScopeOpen() || writeCheck.current) return false;
      const valid = capture();
      if (!valid()) return false;
      writeCheck.current = true;
      try {
        const result = await members.refetch();
        return (
          valid() &&
          isScopeOpen() &&
          result.isSuccess &&
          result.data.some(
            (member) =>
              member.user_id === userId &&
              member.workspace_id === workspace.id &&
              (member.role === "owner" || member.role === "admin"),
          )
        );
      } finally {
        writeCheck.current = false;
      }
    },
    revalidate: async () => {
      const valid = capture();
      if (!isScopeOpen()) return false;
      const result = await members.refetch();
      return (
        valid() &&
        isScopeOpen() &&
        result.isSuccess &&
        result.data.some(
          (member) => member.user_id === userId && member.workspace_id === workspace.id,
        )
      );
    },
  };
  return knowledgeBaseId ? (
    <KnowledgeBaseDetail
      {...props}
      knowledgeBaseId={knowledgeBaseId}
      workspaceName={workspace.name}
      isScopeOpen={isScopeOpen}
    />
  ) : (
    <KnowledgeBaseList {...props} />
  );
}
