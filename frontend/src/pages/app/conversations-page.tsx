import { useNavigate } from "react-router";

import { flatItems, useConversations, useMeMutation } from "@/api/me.hooks";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useFmt } from "@/features/platform/format";
import { switchConversation } from "@/features/platform/helpers";
import {
  EmptyState,
  LoadMore,
  QueryState,
} from "@/features/platform/query-state";
import { useT } from "@/i18n";
import { T } from "@/i18n/t";
import { fill } from "@/lib/format";
import { useUi } from "@/store/ui";

export function ConversationsPage() {
  const t = useT();
  const c = t.platform.conversations;
  const fmt = useFmt();
  const navigate = useNavigate();
  const current = useUi((s) => s.sessionId);
  const chats = useConversations();
  // the anonymous chat on screen is claimed before another one replaces it
  const claim = useMeMutation("claim");
  const open = async (sessionId: string) => {
    if (await switchConversation(sessionId, claim.mutateAsync))
      void navigate("/");
  };
  return (
    <section aria-labelledby="conversations-title" className="space-y-4">
      <PageHeader id="conversations-title" title={c.title} lead={c.lead} />
      <QueryState query={chats}>
        {(data) => {
          const items = flatItems(data.pages);
          if (items.length === 0) return <EmptyState text={c.empty} />;
          return (
            <>
              <ul className="space-y-3">
                {items.map((chat) => (
                  <li key={chat.session_id}>
                    <Card>
                      <CardHeader>
                        <CardTitle>
                          {chat.title ? (
                            <span>{chat.title}</span>
                          ) : (
                            <T>{c.untitled}</T>
                          )}
                        </CardTitle>
                        <CardAction>
                          <Button
                            size="sm"
                            variant={
                              chat.session_id === current
                                ? "default"
                                : "outline"
                            }
                            disabled={claim.isPending}
                            onClick={() => void open(chat.session_id)}
                          >
                            <T>{c.open}</T>
                          </Button>
                        </CardAction>
                      </CardHeader>
                      <CardContent className="text-sm text-muted-foreground">
                        <T>{fill(c.messages, { n: chat.message_count })}</T> ·{" "}
                        <T>{c.updated}</T> {fmt.day(chat.updated_at)}
                      </CardContent>
                    </Card>
                  </li>
                ))}
              </ul>
              <LoadMore {...chats} />
            </>
          );
        }}
      </QueryState>
    </section>
  );
}
