"use client";
import { useCallback, useState } from "react";
import { useDropzone } from "react-dropzone";
import { UploadCloud } from "lucide-react";
import { api, type DocumentOut } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import IngestStatusList from "./IngestStatusList";

export default function Dropzone() {
  const [uploaded, setUploaded] = useState<DocumentOut[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onDrop = useCallback(async (accepted: File[]) => {
    if (!accepted.length) return;
    setBusy(true);
    setError(null);
    try {
      for (const f of accepted) {
        const doc = await api.uploadDocument(f);
        setUploaded((prev) => [doc, ...prev]);
      }
    } catch (e: any) {
      setError(e.message || "upload failed");
    } finally {
      setBusy(false);
    }
  }, []);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      "application/pdf": [".pdf"],
      "image/*": [".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"],
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document": [".docx"],
      "text/plain": [".txt", ".md"],
    },
    multiple: true,
  });

  return (
    <div className="space-y-6">
      <div
        {...getRootProps()}
        className={cn(
          "rounded-xl border-2 border-dashed border-muted-foreground/30 bg-card p-12 text-center transition",
          isDragActive && "border-primary bg-accent"
        )}
      >
        <input {...getInputProps()} />
        <UploadCloud className="mx-auto h-10 w-10 text-muted-foreground" />
        <p className="mt-3 text-lg font-medium">Drop documents here</p>
        <p className="text-sm text-muted-foreground">
          PDFs, images (handwriting OK), DOCX, text. Routing decides between text extraction, Tesseract, and
          Gemini Vision.
        </p>
        <Button type="button" className="mt-4" disabled={busy}>
          {busy ? "Uploading…" : "Or choose files"}
        </Button>
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <IngestStatusList docs={uploaded} />
    </div>
  );
}
