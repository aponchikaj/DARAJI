// Small pure helpers used by the platform pages (kept out of page files for fast refresh).
import {
  CHANNELS,
  NOTIFICATION_KINDS,
  type Consent,
  type ConsentKind,
  type Notification,
  type NotificationSetting,
} from "@/api/me.schemas";
import { useUi } from "@/store/ui";

/** Switch the agent workspace (/) to a past chat: the chat panel then loads its server transcript. */
export function openConversation(sessionId: string) {
  useUi.setState({
    sessionId,
    turns: [],
    currentMandateId: null,
    currentOrderId: null,
    mandateStamp: null,
    orderStamp: null,
  });
}

/**
 * Open a past chat without losing the one on screen: when the current chat has messages and is not the
 * target, it is first claimed for the signed-in user (POST /api/me/claim; idempotent, only ownerless
 * rows change), so it shows up in /conversations afterwards. A failed claim keeps the current chat open
 * (the error toasts) and returns false.
 */
export async function switchConversation(
  target: string,
  claim: (sessionId: string) => Promise<unknown>,
): Promise<boolean> {
  const { sessionId, turns } = useUi.getState();
  if (sessionId !== target && turns.length > 0) {
    try {
      await claim(sessionId);
    } catch {
      return false;
    }
  }
  openConversation(target);
  return true;
}

/** In-app links only ("/orders/..."); anything else is not rendered as a link. */
export function internalLink(
  n: Pick<Notification, "order_id" | "link">,
): string | null {
  if (n.link && n.link.startsWith("/") && !n.link.startsWith("//"))
    return n.link;
  if (n.order_id) return `/orders/${encodeURIComponent(n.order_id)}`;
  return null;
}

/** Trigger a browser download of a JSON value. */
export function downloadJson(data: unknown, filename: string) {
  const blob = new Blob([JSON.stringify(data, null, 2)], {
    type: "application/json",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

/** Every kind x channel pair; a pair the server did not send is on for in_app, off for email. */
export function matrixFrom(
  items: NotificationSetting[],
): NotificationSetting[] {
  return NOTIFICATION_KINDS.flatMap((kind) =>
    CHANNELS.map((channel) => ({
      kind,
      channel,
      enabled:
        items.find((x) => x.kind === kind && x.channel === channel)?.enabled ??
        channel === "in_app",
    })),
  );
}

/** Where a 401 sends the user: the login page, back here afterwards (same form as RequireAuth). */
export function loginPath(pathname: string, search = ""): string {
  return `/login?next=${encodeURIComponent(pathname + search)}`;
}

/** Whether the newest recorded version of one consent kind is granted (none recorded = not granted). */
export function latestConsent(items: Consent[], kind: ConsentKind): boolean {
  const mine = items.filter((c) => c.kind === kind);
  if (!mine.length) return false;
  return mine.reduce((a, b) => (b.updated_at > a.updated_at ? b : a)).granted;
}
