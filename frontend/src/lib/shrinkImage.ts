/**
 * Reduce a phone photo before uploading it: a 5 MB camera shot becomes ~150 KB, which
 * matters on mobile data. The server resizes and re-encodes again, so this is only a
 * bandwidth optimisation. If the browser cannot decode the file (e.g. an unusual
 * format) the original is sent unchanged and the server decides.
 */
export async function shrinkImage(file: File, maxSide = 1200, quality = 0.85): Promise<Blob> {
  try {
    // "from-image" applies the phone's rotation so portrait photos stay upright.
    const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));

    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) return file;
    ctx.fillStyle = "#ffffff"; // JPEG has no transparency: avoid black backgrounds
    ctx.fillRect(0, 0, width, height);
    ctx.drawImage(bitmap, 0, 0, width, height);
    bitmap.close();

    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", quality),
    );
    // Never make it bigger than what we were given.
    return blob && blob.size < file.size ? blob : file;
  } catch {
    return file;
  }
}
