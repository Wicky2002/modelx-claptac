import { useEffect, useState } from "react";
import { token } from "../api";

/** A report's photo. Fetched with the access code (an <img src> cannot send it), then shown. */
export function ReportPhoto({ id, alt, onClick }: { id: string; alt: string; onClick?: (url: string) => void }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let revoke = "";
    const headers: Record<string, string> = token.get() ? { "X-Operator-Token": token.get() } : {};
    fetch(`/field/reports/${encodeURIComponent(id)}/photo`, { headers })
      .then((r) => (r.ok ? r.blob() : Promise.reject(r.status)))
      .then((b) => { revoke = URL.createObjectURL(b); setUrl(revoke); })
      .catch(() => setFailed(true));
    return () => { if (revoke) URL.revokeObjectURL(revoke); };
  }, [id]);
  if (failed) return <div className="noimg">Photo unavailable</div>;
  if (!url) return <div className="noimg">Loading photo…</div>;
  return <img src={url} alt={alt} onClick={() => onClick?.(url)} />;
}

/** Read a picked or captured photo as a data URL; large ones are scaled down first. */
export async function readPhoto(file: File): Promise<string> {
  const asDataUrl = (blob: Blob) => new Promise<string>((ok, fail) => {
    const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = () => fail(r.error); r.readAsDataURL(blob);
  });
  if (file.size <= 5 * 1024 * 1024) return asDataUrl(file); // keep it whole, with the camera's own time
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, 2048 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale); canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.85);
}
