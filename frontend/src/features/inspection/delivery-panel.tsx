import {
  Camera,
  CheckCircle2,
  FileImage,
  Loader2,
  PackageCheck,
  TriangleAlert,
  Truck,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import {
  useAnswerOffer,
  useConfirmOk,
  useDemoDeliver,
  useInspection,
  useUploadPhotos,
} from "@/api/hooks";
import type { OrderView, Verdict } from "@/api/schemas";
import { Ka } from "@/components/ka";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Textarea } from "@/components/ui/textarea";
import { useLocale, useT } from "@/i18n";
import { T } from "@/i18n/t";
import { formatGel } from "@/lib/format";
import { cn } from "@/lib/utils";

import { agreementBadge } from "./agreement";
import { checkPhotos, PHOTO_ACCEPT } from "./photo-rules";

function signalLabel(signal: string, labels: Record<string, string>): string {
  const [key, ref] = signal.split(":");
  const label = labels[key] ?? key;
  return ref ? `${label} (${ref})` : label;
}

export function FraudSignals({ signals }: { signals: string[] }) {
  const t = useT();
  if (!signals.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <T className="text-xs text-muted-foreground">{t.delivery.fraud}</T>
      {signals.map((s) => (
        <Badge key={s} variant="destructive" className="gap-1">
          <TriangleAlert className="size-3" aria-hidden />
          <T>{signalLabel(s, t.fraudSignal)}</T>
        </Badge>
      ))}
    </div>
  );
}

/** The inspector's structured verdict. Reused by the human console. */
/** Sample agreement badge and the backup-model note, from GET /orders/{id}/inspection. */
function InspectionMeta({ orderId }: { orderId: string }) {
  const t = useT();
  const inspection = useInspection(orderId);
  if (!inspection.data) return null;
  const badge = agreementBadge(inspection.data);
  return (
    <>
      {badge && (
        <Badge
          variant={badge.tone === "ok" ? "secondary" : "outline"}
          className={cn("gap-1", badge.tone === "warn" && "text-warning")}
        >
          {badge.tone === "ok" ? (
            <CheckCircle2 className="size-3" aria-hidden />
          ) : (
            <TriangleAlert className="size-3" aria-hidden />
          )}
          {badge.ratio && <span className="tabular-nums">{badge.ratio}</span>}
          <T>
            {badge.tone === "ok" || badge.ratio
              ? t.delivery.agreed
              : t.delivery.samplesDisagreed}
          </T>
        </Badge>
      )}
      {inspection.data.degraded && (
        <Alert className="basis-full">
          <TriangleAlert aria-hidden />
          <AlertDescription>
            <T>{t.delivery.backupNote}</T>
          </AlertDescription>
        </Alert>
      )}
    </>
  );
}

export function VerdictCard({
  verdict,
  orderId,
}: {
  verdict: Verdict;
  orderId?: string;
}) {
  const t = useT();
  const pct = Math.round(verdict.confidence * 100);
  const rows = [
    {
      label: t.delivery.productMatch,
      value: verdict.product_match,
      bad: verdict.product_match === "mismatch",
    },
    {
      label: t.delivery.damage,
      value: verdict.damage,
      bad: verdict.damage === "major",
    },
    {
      label: t.delivery.evidence,
      value: verdict.evidence_quality,
      bad: verdict.evidence_quality === "unclear",
    },
  ];
  return (
    <div className="space-y-3 rounded-lg border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <T as="h3" className="text-sm font-medium">
          {t.delivery.verdict}
        </T>
        {orderId && <InspectionMeta orderId={orderId} />}
      </div>
      <dl className="grid grid-cols-3 gap-2 text-sm">
        {rows.map((r) => (
          <div key={r.label}>
            <dt className="text-xs text-muted-foreground">
              <T>{r.label}</T>
            </dt>
            <dd className={cn("font-medium", r.bad && "text-destructive")}>
              <T>{t.verdictValue[r.value] ?? r.value}</T>
            </dd>
          </div>
        ))}
      </dl>
      <div className="space-y-1">
        <div className="flex justify-between text-xs text-muted-foreground">
          <T>{t.delivery.confidence}</T>
          <span className="tabular-nums">{pct}%</span>
        </div>
        <Progress value={pct} aria-label={t.delivery.confidence} />
      </div>
      {verdict.findings_ka.length > 0 && (
        <ul className="list-disc space-y-0.5 pl-5 text-sm">
          {verdict.findings_ka.map((f) => (
            <li key={f}>
              <Ka>{f}</Ka>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Preview({ file, onRemove }: { file: File; onRemove: () => void }) {
  const t = useT();
  const [url, setUrl] = useState<string | null>(null);
  const [broken, setBroken] = useState(false);
  useEffect(() => {
    const reader = new FileReader();
    reader.onload = () =>
      setUrl(typeof reader.result === "string" ? reader.result : null);
    reader.readAsDataURL(file);
    return () => reader.abort();
  }, [file]);
  return (
    <li className="relative size-20 overflow-hidden rounded-md border bg-muted">
      {url && !broken ? (
        <img
          src={url}
          alt={file.name}
          className="size-full object-cover"
          onError={() => setBroken(true)}
        />
      ) : (
        <div className="flex size-full flex-col items-center justify-center gap-1 p-1 text-center">
          <FileImage className="size-5 text-muted-foreground" aria-hidden />
          <span className="w-full truncate text-[10px]">{file.name}</span>
        </div>
      )}
      <Button
        type="button"
        size="icon-xs"
        variant="secondary"
        className="absolute top-1 right-1"
        onClick={onRemove}
        aria-label={`${t.delivery.remove} ${file.name}`}
      >
        <X aria-hidden />
      </Button>
    </li>
  );
}

function PhotoUpload({
  orderId,
  attempt,
}: {
  orderId: string;
  attempt: number;
}) {
  const t = useT();
  const upload = useUploadPhotos();
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [complaint, setComplaint] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  function add(list: FileList | null) {
    if (!list) return;
    const { accepted, rejected } = checkPhotos(files.length, Array.from(list));
    const first = rejected[0];
    setError(
      first
        ? `${first.file.name}: ${
            first.reason === "size"
              ? t.delivery.tooBig
              : first.reason === "count"
                ? t.delivery.tooMany
                : t.delivery.notImage
          }`
        : null,
    );
    if (accepted.length) setFiles((cur) => [...cur, ...accepted]);
  }

  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (files.length)
          upload.mutate(
            { orderId, files, complaint },
            { onSuccess: () => setFiles([]) },
          );
      }}
    >
      <div
        className={cn(
          "flex flex-col items-center gap-2 rounded-lg border border-dashed p-4 text-center transition-colors",
          dragging && "border-primary bg-muted",
        )}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          add(e.dataTransfer.files);
        }}
      >
        <Camera className="size-6 text-muted-foreground" aria-hidden />
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => input.current?.click()}
        >
          <T>{t.delivery.upload}</T>
        </Button>
        <T as="p" className="text-xs text-muted-foreground">
          {t.delivery.uploadHint}
        </T>
        <input
          ref={input}
          type="file"
          accept={PHOTO_ACCEPT}
          capture="environment"
          multiple
          className="sr-only"
          tabIndex={-1}
          onChange={(e) => {
            add(e.target.files);
            e.target.value = "";
          }}
        />
      </div>
      {error && (
        <T as="p" className="text-sm text-destructive" role="alert">
          {error}
        </T>
      )}
      {files.length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {files.map((f, i) => (
            <Preview
              key={`${f.name}-${i}`}
              file={f}
              onRemove={() => setFiles((cur) => cur.filter((_, j) => j !== i))}
            />
          ))}
        </ul>
      )}
      {attempt === 0 && (
        <Textarea
          value={complaint}
          onChange={(e) => setComplaint(e.target.value)}
          placeholder={t.delivery.complaint}
          aria-label={t.delivery.complaint}
          rows={2}
        />
      )}
      <Button type="submit" disabled={!files.length || upload.isPending}>
        {upload.isPending && <Loader2 className="animate-spin" aria-hidden />}
        <T>{upload.isPending ? t.delivery.checking : t.delivery.send}</T>
      </Button>
    </form>
  );
}

function OfferCard({ order }: { order: OrderView }) {
  const t = useT();
  const locale = useLocale();
  const answer = useAnswerOffer();
  const busy = answer.isPending;
  return (
    <Alert>
      <PackageCheck aria-hidden />
      <AlertTitle>
        <T>{t.delivery.offerTitle}</T>
      </AlertTitle>
      <AlertDescription className="space-y-3">
        <p>
          <T>{t.delivery.offerText}</T>{" "}
          <strong className="tabular-nums">
            {formatGel(order.pending_offer!, locale)}
          </strong>{" "}
          <T>{t.delivery.offerInstead}</T>{" "}
          <span className="tabular-nums line-through">
            {formatGel(order.total, locale)}
          </span>
        </p>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            onClick={() =>
              answer.mutate({ orderId: order.order_id, accept: true })
            }
            disabled={busy}
          >
            <T>{t.delivery.accept}</T>
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() =>
              answer.mutate({ orderId: order.order_id, accept: false })
            }
            disabled={busy}
          >
            <T>{t.delivery.decline}</T>
          </Button>
        </div>
      </AlertDescription>
    </Alert>
  );
}

const SHOWN: ReadonlySet<OrderView["state"]> = new Set([
  "HELD",
  "INSPECTING",
  "HUMAN_REVIEW",
  "CAPTURED",
  "PARTIAL_CAPTURED",
  "RELEASED",
]);

/** After the hold: deliver (demo), "all good", or photos -> inspector verdict -> settlement. */
export function DeliveryPanel({ order }: { order: OrderView }) {
  const t = useT();
  const deliver = useDemoDeliver();
  const confirmOk = useConfirmOk();
  const [reporting, setReporting] = useState(false);

  if (!SHOWN.has(order.state)) return null;
  const settled = !["HELD", "INSPECTING"].includes(order.state);
  if (settled && !order.verdict) return null;

  const asks = order.verdict?.missing_evidence_ka ?? [];
  const needMore = order.state === "INSPECTING" && order.pending_offer == null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Truck className="size-4" aria-hidden />
          <T as="h2">{t.delivery.title}</T>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {order.state === "HELD" && !order.delivered_at && (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <T className="text-sm text-muted-foreground">
              {t.delivery.waiting}
            </T>
            <Button
              size="sm"
              variant="outline"
              onClick={() => deliver.mutate({ orderId: order.order_id })}
              disabled={deliver.isPending}
            >
              {deliver.isPending && (
                <Loader2 className="animate-spin" aria-hidden />
              )}
              <T>{t.delivery.markDelivered}</T>
            </Button>
          </div>
        )}

        {order.state === "HELD" && order.delivered_at && !reporting && (
          <div className="space-y-2">
            <T as="p" className="text-sm">
              {t.delivery.delivered}
            </T>
            <div className="flex flex-wrap gap-2">
              <Button
                onClick={() => confirmOk.mutate(order.order_id)}
                disabled={confirmOk.isPending}
              >
                {confirmOk.isPending ? (
                  <Loader2 className="animate-spin" aria-hidden />
                ) : (
                  <CheckCircle2 aria-hidden />
                )}
                <T>{t.delivery.allGood}</T>
              </Button>
              <Button variant="outline" onClick={() => setReporting(true)}>
                <T>{t.delivery.problem}</T>
              </Button>
            </div>
          </div>
        )}

        {order.state === "HELD" && reporting && (
          <PhotoUpload orderId={order.order_id} attempt={0} />
        )}

        {order.verdict && (
          <VerdictCard verdict={order.verdict} orderId={order.order_id} />
        )}
        <FraudSignals signals={order.fraud_signals} />

        {order.state === "INSPECTING" && order.pending_offer != null && (
          <OfferCard order={order} />
        )}

        {needMore && (
          <div className="space-y-3">
            <Alert>
              <Camera aria-hidden />
              <AlertTitle>
                <T>{t.delivery.moreTitle}</T>
              </AlertTitle>
              {asks.length > 0 && (
                <AlertDescription>
                  <ul className="list-disc pl-5">
                    {asks.map((a) => (
                      <li key={a}>
                        <Ka>{a}</Ka>
                      </li>
                    ))}
                  </ul>
                </AlertDescription>
              )}
            </Alert>
            <PhotoUpload
              orderId={order.order_id}
              attempt={order.inspection_attempts}
            />
          </div>
        )}

        {order.state === "HUMAN_REVIEW" && (
          <Alert>
            <TriangleAlert aria-hidden />
            <AlertTitle>
              <T>{t.delivery.human}</T>
            </AlertTitle>
            <AlertDescription>
              <Link to="/review" className="underline underline-offset-4">
                <T>{t.delivery.openReview}</T>
              </Link>
            </AlertDescription>
          </Alert>
        )}
      </CardContent>
    </Card>
  );
}
