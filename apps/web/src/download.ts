/** Hands a file to the browser to save. */
export function download(file: unknown, name: string): void {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file as Blob);
  link.download = name;
  link.click();
  // The download has its own hold on the file by then
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}
