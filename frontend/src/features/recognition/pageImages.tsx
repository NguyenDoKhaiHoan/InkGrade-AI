import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { getBlob } from "../../services/http";
import type { SubmissionPage } from "../../types";

export type PageImage =
  | { status: "none" }
  | { status: "loading" }
  | { status: "error" }
  | { status: "ready"; src: string; width: number; height: number };

export type PageImages = {
  pages: Record<number, PageImage>;
  retry: () => void;
};

/** URL có scheme (https:, blob:, data:) được dùng trực tiếp; còn lại là đường dẫn API cần token. */
const ABSOLUTE_URL = /^[a-z][a-z\d+.-]*:/i;

function naturalSize(src: string): Promise<{ width: number; height: number }> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve({ width: image.naturalWidth, height: image.naturalHeight });
    image.onerror = () => reject(new Error("Image failed to load"));
    image.src = src;
  });
}

/**
 * Tải ảnh gốc các trang của một bài làm và kích thước thật của ảnh, để vẽ khung `bbox`
 * đúng chỗ. Ảnh tải qua API được giữ dưới dạng object URL và thu hồi khi rời bài.
 */
export function usePageImages(pages: SubmissionPage[]): PageImages {
  const key = pages.map((p) => `${p.page_number}|${p.image_url ?? ""}`).join("\n");
  const [state, setState] = useState<Record<number, PageImage>>({});
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const entries = key
      ? key.split("\n").map((line) => {
          const [page, ...url] = line.split("|");
          return { pageNumber: Number(page), url: url.join("|") };
        })
      : [];
    const controller = new AbortController();
    const created: string[] = [];
    let active = true;

    setState(
      Object.fromEntries(entries.map((e) => [e.pageNumber, e.url ? { status: "loading" } : { status: "none" }])),
    );

    for (const { pageNumber, url } of entries) {
      if (!url) continue;
      void (async () => {
        try {
          let src = url;
          if (!ABSOLUTE_URL.test(url)) {
            src = URL.createObjectURL(await getBlob(url, controller.signal));
            if (!active) {
              URL.revokeObjectURL(src);
              return;
            }
            created.push(src);
          }
          const size = await naturalSize(src);
          if (active) setState((s) => ({ ...s, [pageNumber]: { status: "ready", src, ...size } }));
        } catch {
          if (active) setState((s) => ({ ...s, [pageNumber]: { status: "error" } }));
        }
      })();
    }

    return () => {
      active = false;
      controller.abort();
      created.forEach((src) => URL.revokeObjectURL(src));
    };
  }, [key, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return useMemo(() => ({ pages: state, retry }), [state, retry]);
}

const PageImagesContext = createContext<PageImages>({ pages: {}, retry: () => undefined });

export const PageImagesProvider = PageImagesContext.Provider;

export function usePageImagesContext(): PageImages {
  return useContext(PageImagesContext);
}

/** Bài có ít nhất một trang kèm URL ảnh gốc. */
export function hasPageImages(pages: SubmissionPage[]): boolean {
  return pages.some((p) => Boolean(p.image_url));
}
