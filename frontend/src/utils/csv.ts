/** Ô CSV an toàn: bọc ngoặc kép và chặn công thức bảng tính. */
export function csvCell(value: string | number): string {
  let text = String(value);
  if (/^[\t\r\n]|^\s*[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

/** Tải bảng thành tệp CSV UTF-8 có BOM, để Excel đọc đúng tiếng Việt. */
export function downloadCsv(fileName: string, rows: (string | number)[][]) {
  const csv = "\uFEFF" + rows.map((row) => row.map(csvCell).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName.replace(/[\\/:*?"<>|]+/g, "-");
  link.click();
  URL.revokeObjectURL(url);
}
