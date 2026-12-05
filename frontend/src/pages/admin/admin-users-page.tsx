import { useState } from "react";
import { toast } from "sonner";

import { flatItems, useAdminUsers, useMeMutation } from "@/api/me.hooks";
import { ROLES, type AdminUser, type Role } from "@/api/me.schemas";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  NativeSelect,
  NativeSelectOption,
} from "@/components/ui/native-select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useFmt } from "@/features/platform/format";
import {
  EmptyState,
  LoadMore,
  QueryState,
} from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";

function RoleCell({ user }: { user: AdminUser }) {
  const t = useT();
  const a = t.platform.admin;
  const [role, setRole] = useState<Role>(user.role);
  const save = useMeMutation("setRole");
  const id = `role-${user.user_id}`;
  return (
    <div className="flex items-center gap-2">
      <Label htmlFor={id} className="sr-only">
        <T>{a.setRole}</T>
      </Label>
      <NativeSelect
        id={id}
        value={role}
        onChange={(e) => setRole(e.target.value as Role)}
      >
        {ROLES.map((r) => (
          <NativeSelectOption key={r} value={r}>
            {a.role[r]}
          </NativeSelectOption>
        ))}
      </NativeSelect>
      <Button
        size="sm"
        variant="outline"
        disabled={role === user.role || save.isPending}
        onClick={() =>
          save.mutate(
            { userId: user.user_id, role },
            { onSuccess: () => toast.success(a.roleChanged) },
          )
        }
      >
        <T>{t.platform.common.save}</T>
      </Button>
    </div>
  );
}

export function AdminUsersPage() {
  const t = useT();
  const a = t.platform.admin;
  const fmt = useFmt();
  const [draft, setDraft] = useState("");
  const [q, setQ] = useState("");
  const users = useAdminUsers(q);
  return (
    <section aria-labelledby="admin-users-title" className="space-y-4">
      <PageHeader
        id="admin-users-title"
        title={a.usersTitle}
        lead={a.usersLead}
      />
      <form
        className="flex max-w-md items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setQ(draft.trim());
        }}
      >
        <div className="flex-1 space-y-1.5">
          <Label htmlFor="user-search">
            <T>{a.search}</T>
          </Label>
          <Input
            id="user-search"
            type="search"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
        </div>
        <Button type="submit" variant="outline">
          <T>{a.search}</T>
        </Button>
      </form>
      <QueryState query={users}>
        {(data) => {
          const items = flatItems(data.pages);
          if (items.length === 0) return <EmptyState text={a.empty} />;
          return (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>
                      <T>{a.email}</T>
                    </TableHead>
                    <TableHead>
                      <T>{a.name}</T>
                    </TableHead>
                    <TableHead>
                      <T>{a.setRole}</T>
                    </TableHead>
                    <TableHead>
                      <T>{a.joined}</T>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {items.map((u) => (
                    <TableRow key={u.user_id}>
                      <TableCell>{u.email ?? "—"}</TableCell>
                      <TableCell>{u.full_name ?? "—"}</TableCell>
                      <TableCell>
                        <RoleCell key={`${u.user_id}-${u.role}`} user={u} />
                      </TableCell>
                      <TableCell>{fmt.day(u.created_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <LoadMore {...users} />
            </>
          );
        }}
      </QueryState>
    </section>
  );
}
