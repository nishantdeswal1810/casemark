import Dropzone from "@/components/upload/Dropzone";

export default function UploadPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Upload documents</h1>
        <p className="text-sm text-muted-foreground">
          The router decides per page whether to use the text layer, Tesseract, or Gemini Vision. Low-confidence
          pages are flagged in citations downstream.
        </p>
      </div>
      <Dropzone />
    </div>
  );
}
