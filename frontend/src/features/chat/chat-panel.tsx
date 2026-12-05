import {
  Bookmark,
  Bot,
  CheckCircle2,
  ListChecks,
  CircleAlert,
  Loader2,
  MessageSquarePlus,
  PackageX,
  RefreshCw,
  Send,
  ShieldCheck,
  User,
  XCircle,
} from "lucide-react";
import { memo, useEffect, useRef, useState } from "react";

import { ApiError } from "@/api/client";
import { useIsMutating } from "@tanstack/react-query";

import { useChatEvents } from "@/api/chat-events";
import {
  useChat,
  useChatCost,
  useChatHistory,
  useChatReset,
  useChatSteps,
  useHealth,
} from "@/api/hooks";
import type {
  AgentStep,
  ChatEvent,
  ErrorKind,
  Outcome,
  PlanEvent,
  PreferenceSavedEvent,
  ProductResearchEvent,
} from "@/api/schemas";
import { Ka } from "@/components/ka";
import { ResearchCard } from "@/features/chat/research-card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { OutcomeBadge } from "@/features/policy/policy-panel";
import { useLocale, useT } from "@/i18n";
import { T } from "@/i18n/t";
import { cn } from "@/lib/utils";
import { useUi } from "@/store/ui";

import { collectSources } from "./citations";
import { CitedText, SourcesList } from "./kb-sources";
import { PreferencesPopover } from "./preferences-popover";
import { formatPrefValue, prefLabel } from "./preferences";
import {
  awaitingReply,
  canRetry,
  mergeHistory,
  stepsForTurn,
  type Turn,
} from "./transcript";

/** What to tell the user under a failed reply, by LLMError kind. */
function errorHint(
  kind: ErrorKind | null | undefined,
  t: ReturnType<typeof useT>,
): string | null {
  switch (kind) {
    case "unavailable":
      return t.chat.errorUnavailable;
    case "refused":
      return t.chat.errorRefused;
    case "auth":
      return t.chat.errorAuth;
    case "truncated":
    case "invalid":
      return t.chat.errorInvalid;
    default:
      return null;
  }
}

function StepList({ steps }: { steps: AgentStep[] }) {
  return (
    <ol className="space-y-1" aria-live="polite">
      {steps.map((s) => (
        <li key={s.i} className="flex gap-2 text-xs">
          {s.status === "running" ? (
            <Loader2
              className="mt-0.5 size-3.5 shrink-0 animate-spin text-muted-foreground"
              aria-hidden
            />
          ) : s.status === "done" ? (
            <CheckCircle2
              className="mt-0.5 size-3.5 shrink-0 text-success"
              aria-hidden
            />
          ) : (
            <XCircle
              className="mt-0.5 size-3.5 shrink-0 text-destructive"
              aria-hidden
            />
          )}
          <span className="min-w-0">
            <span className="font-mono text-muted-foreground">{s.tool}</span>{" "}
            <Ka>{s.result_ka ?? s.label_ka}</Ka>
          </span>
        </li>
      ))}
    </ol>
  );
}

function EventLine({ e }: { e: ChatEvent }) {
  const t = useT();
  const locale = useLocale();
  const line =
    "flex items-center gap-2 rounded-md bg-muted/60 px-2 py-1.5 text-xs";
  switch (e.type) {
    case "mandate_draft":
      return (
        <p className={line}>
          <ShieldCheck className="size-3.5" aria-hidden />
          <T>{t.chat.mandateDraft}</T>
        </p>
      );
    case "comparison":
      return (
        <p className={line}>
          <CheckCircle2 className="size-3.5" aria-hidden />
          <T>{t.chat.comparison}</T>
        </p>
      );
    case "out_of_stock":
      return (
        <p className={cn(line, "text-destructive")}>
          <PackageX className="size-3.5" aria-hidden />
          <T>{t.chat.outOfStock}</T>
          <span className="font-mono">
            {"product_id" in e ? String(e.product_id) : ""}
          </span>
        </p>
      );
    case "decision":
      return (
        <div className={cn(line, "flex-wrap")}>
          <T>{t.chat.decision}</T>
          {"outcome" in e && <OutcomeBadge outcome={e.outcome as Outcome} />}
        </div>
      );
    case "product_research":
      return "verdict" in e && "chosen" in e ? (
        <ResearchCard e={e as ProductResearchEvent} />
      ) : null;
    case "preference_saved": {
      const p = e as PreferenceSavedEvent;
      return (
        <p className={line}>
          <Bookmark className="size-3.5 shrink-0" aria-hidden />
          <T>{t.chat.memory.saved}</T>
          <span className="min-w-0 truncate">
            <T>{prefLabel(p.key, t.chat.memory.keys)}</T>:{" "}
            <span lang="ka">{formatPrefValue(p.key, p.value, locale)}</span>
          </span>
        </p>
      );
    }
    case "plan": {
      const n = (e as PlanEvent).candidates?.length ?? 0;
      return (
        <p className={line}>
          <ListChecks className="size-3.5 shrink-0" aria-hidden />
          <T>{t.chat.planCommitted.replace("{n}", String(n))}</T>
        </p>
      );
    }
    case "loop_limit":
      return (
        <p className={cn(line, "text-destructive")}>
          <CircleAlert className="size-3.5" aria-hidden />
          <T>{t.chat.loopLimit}</T>
        </p>
      );
    default:
      return null;
  }
}

/**
 * One transcript entry. Memoized: every keystroke in the textarea and every 1 s steps poll re-rendered
 * the whole transcript (citation parsing included); a turn object only changes when its message does.
 */
export const Message = memo(function Message({
  turn,
  onRetry,
  retrying,
}: {
  turn: Turn;
  /** Set on the last turn when it is a retryable error: re-sends the previous user message. */
  onRetry?: () => void;
  retrying?: boolean;
}) {
  const t = useT();
  const agent = turn.role === "agent";
  const hint = agent && turn.error ? errorHint(turn.errorKind, t) : null;
  const sources = agent ? collectSources(turn.events, turn.text) : [];
  const [cite, setCite] = useState<{ id: string; n: number } | null>(null);
  return (
    <li className={cn("flex gap-2", !agent && "flex-row-reverse")}>
      <span
        className={cn(
          "mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full",
          agent ? "bg-primary text-primary-foreground" : "bg-muted",
        )}
        aria-hidden
      >
        {agent ? <Bot className="size-3.5" /> : <User className="size-3.5" />}
      </span>
      <div
        className={cn("min-w-0 max-w-[85%] space-y-2", !agent && "text-right")}
      >
        <span className="sr-only">
          <T>{agent ? t.chat.agent : t.chat.you}</T>
        </span>
        {turn.steps.length > 0 && <StepList steps={turn.steps} />}
        {turn.text && sources.length > 0 ? (
          <p
            lang="ka"
            className="inline-block rounded-lg bg-muted px-3 py-2 text-left text-sm whitespace-pre-wrap"
          >
            <CitedText
              text={turn.text}
              sources={sources}
              onCite={(id) => setCite((c) => ({ id, n: (c?.n ?? 0) + 1 }))}
            />
          </p>
        ) : (
          turn.text && (
            <Ka
              as="p"
              className={cn(
                "inline-block rounded-lg px-3 py-2 text-left text-sm whitespace-pre-wrap",
                agent ? "bg-muted" : "bg-primary text-primary-foreground",
                turn.error && "bg-destructive/10 text-destructive",
              )}
            >
              {turn.text}
            </Ka>
          )
        )}
        {sources.length > 0 && (
          <SourcesList sources={sources} highlight={cite} />
        )}
        {agent && turn.provider === "groq" && (
          <Badge
            variant="outline"
            className="ml-1 align-top text-[10px]"
            title={t.chat.backupModelHint}
          >
            <T>{t.chat.backupModel}</T>
          </Badge>
        )}
        {(hint || onRetry) && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            {hint && <T>{hint}</T>}
            {onRetry && (
              <Button
                size="sm"
                variant="outline"
                onClick={onRetry}
                disabled={retrying}
              >
                <RefreshCw aria-hidden />
                <T>{t.chat.retry}</T>
              </Button>
            )}
          </div>
        )}
        {turn.events.map((e, i) => (
          <EventLine key={i} e={e} />
        ))}
      </div>
    </li>
  );
});

/**
 * The message box. Its text lives here, not in ChatPanel: a keystroke re-renders only this form, not the
 * transcript, the header queries and the dialogs.
 */
function Composer({
  busy,
  onSend,
}: {
  busy: boolean;
  onSend: (message: string) => void;
}) {
  const t = useT();
  const [text, setText] = useState("");
  function send() {
    const msg = text.trim();
    if (!msg || busy) return;
    setText("");
    onSend(msg);
  }
  return (
    <form
      className="flex items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
    >
      <Textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            send();
          }
        }}
        placeholder={t.chat.placeholder}
        aria-label={t.chat.placeholder}
        rows={2}
        className="min-h-0 resize-none"
      />
      <Button
        type="submit"
        size="icon"
        disabled={!text.trim() || busy}
        aria-label={t.chat.send}
      >
        {busy ? (
          <Loader2 className="animate-spin" aria-hidden />
        ) : (
          <Send aria-hidden />
        )}
      </Button>
    </form>
  );
}

/** Chat with the shopping agent: live tool steps while it works, events when it answers. */
export function ChatPanel() {
  const t = useT();
  const health = useHealth();
  const sessionId = useUi((s) => s.sessionId);
  const chat = useChat();
  // busy across remounts: a reply still running after navigating away keeps the panel locked
  const busy = useIsMutating({ mutationKey: ["chat", sessionId] }) > 0;
  // AI-24: SSE when it works, the 1 s poll otherwise (and for the rest of the session after a failure)
  const sse = useChatEvents(sessionId, busy);
  const steps = useChatSteps(sessionId, busy, sse.poll);
  const turns = useUi((s) => s.turns);
  const setTurns = useUi((s) => s.setTurns);
  const [confirmReset, setConfirmReset] = useState(false);
  const end = useRef<HTMLDivElement>(null);

  const agentOff =
    health.data?.llm === "mock" ||
    (chat.error instanceof ApiError && chat.error.status === 503);
  // AI-68: after a reload with an empty local transcript, show the server's one (never a shorter one)
  // wait for health: in mock mode the history route is 503, so never ask before we know the agent is on
  const history = useChatHistory(
    sessionId,
    !!health.data &&
      !agentOff &&
      !busy &&
      (turns.length === 0 || awaitingReply(turns)),
  );
  const reset = useChatReset();
  const cost = useChatCost(sessionId, !agentOff && turns.length > 0);

  useEffect(() => {
    if (history.data && history.data.session_id === sessionId)
      setTurns((t) => mergeHistory(t, history.data));
  }, [history.data, sessionId, setTurns]);
  const retryText = busy ? null : canRetry(turns);
  const live = busy ? stepsForTurn(steps.data, steps.data?.turn ?? -1) : [];

  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [turns.length, live.length]);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Bot className="size-4" aria-hidden />
          <T as="h2">{t.chat.title}</T>
          {!agentOff && cost.data && cost.data.calls > 0 && (
            <span
              className="ml-auto font-mono text-[11px] font-normal text-muted-foreground tabular-nums"
              title={t.chat.costHint}
            >
              {cost.data.calls} <T>{t.chat.calls}</T> · $
              {cost.data.cost_usd.toFixed(4)}
            </span>
          )}
          {!agentOff && (
            <span
              className={cn(!(cost.data && cost.data.calls > 0) && "ml-auto")}
            >
              <PreferencesPopover sessionId={sessionId} />
            </span>
          )}
          {!agentOff && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setConfirmReset(true)}
              disabled={busy || reset.isPending || turns.length === 0}
            >
              <MessageSquarePlus aria-hidden />
              <T>{t.chat.newChat}</T>
            </Button>
          )}
        </CardTitle>
      </CardHeader>
      <Dialog open={confirmReset} onOpenChange={setConfirmReset}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              <T>{t.chat.newChatTitle}</T>
            </DialogTitle>
            <DialogDescription>
              <T>{t.chat.newChatBody}</T>
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmReset(false)}>
              <T>{t.chat.newChatCancel}</T>
            </Button>
            <Button
              disabled={reset.isPending || busy}
              onClick={() =>
                reset.mutate(undefined, {
                  onSettled: () => setConfirmReset(false),
                })
              }
            >
              {reset.isPending && (
                <Loader2 className="animate-spin" aria-hidden />
              )}
              <T>{t.chat.newChatConfirm}</T>
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <CardContent className="space-y-3">
        {agentOff ? (
          <Alert>
            <CircleAlert aria-hidden />
            <AlertDescription>
              <T>{t.chat.off}</T>
            </AlertDescription>
          </Alert>
        ) : (
          <>
            <div className="max-h-[28rem] min-h-24 overflow-y-auto pr-1">
              {turns.length === 0 && !busy ? (
                <T
                  as="p"
                  className="py-6 text-center text-sm text-muted-foreground"
                >
                  {t.chat.empty}
                </T>
              ) : (
                <ol className="space-y-4">
                  {turns.map((turn, i) => (
                    <Message
                      key={turn.id}
                      turn={turn}
                      onRetry={
                        retryText !== null && i === turns.length - 1
                          ? () => chat.mutate(retryText)
                          : undefined
                      }
                      retrying={busy}
                    />
                  ))}
                  {busy && (
                    <li className="flex gap-2">
                      <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground">
                        <Bot className="size-3.5" aria-hidden />
                      </span>
                      <div className="min-w-0 flex-1 space-y-2">
                        {live.length ? (
                          <StepList steps={live} />
                        ) : (
                          <Skeleton className="h-4 w-40" />
                        )}
                        <T as="p" className="text-xs text-muted-foreground">
                          {t.chat.thinking}
                        </T>
                      </div>
                    </li>
                  )}
                </ol>
              )}
              <div ref={end} />
            </div>
            <Composer busy={busy} onSend={(msg) => chat.mutate(msg)} />
          </>
        )}
      </CardContent>
    </Card>
  );
}
