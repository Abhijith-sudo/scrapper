from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import pandas as pd
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError


DOM_SETTLE_SCRIPT = """
(ms) => new Promise((resolve) => {
  let timer;
  let finished = false;
  const finish = () => {
    if (finished) return;
    finished = true;
    observer.disconnect();
    clearTimeout(timer);
    resolve(true);
  };
  const schedule = () => {
    clearTimeout(timer);
    timer = setTimeout(finish, ms);
  };
  const observer = new MutationObserver(schedule);
  observer.observe(document.documentElement || document, {
    subtree: true,
    childList: true,
    attributes: true,
    characterData: true
  });
  schedule();
  // Hard stop in case the page keeps mutating continuously.
  setTimeout(finish, 15000);
})
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract ARIA labels and attributes from <a> elements on supplied public pages."
    )
    parser.add_argument("--input", required=True, help="Input .xlsx file containing page URLs.")
    parser.add_argument("--base-url", required=True, help="Base URL used to resolve relative paths.")
    parser.add_argument("--url-column", default=None, help="Excel column containing URLs (default: first column).")
    parser.add_argument("--output", default="output/anchor_results.xlsx", help="Output .xlsx path.")
    parser.add_argument("--delay", type=float, default=1.0, help="Delay in seconds between pages (default: 1).")
    parser.add_argument("--timeout", type=int, default=45000, help="Navigation timeout in milliseconds.")
    parser.add_argument("--settle-ms", type=int, default=1500, help="DOM quiet period in milliseconds.")
    parser.add_argument("--headless", action="store_true", default=True, help="Run browser headlessly (default).")
    return parser.parse_args()


def load_urls(input_path: str, column: str | None) -> list[str]:
    frame = pd.read_excel(input_path)
    if frame.empty or len(frame.columns) == 0:
        raise ValueError("The input workbook has no rows or columns.")

    selected = column or str(frame.columns[0])
    if selected not in frame.columns:
        raise ValueError(
            f"URL column '{selected}' was not found. Available columns: {', '.join(map(str, frame.columns))}"
        )

    return [
        str(value).strip()
        for value in frame[selected].dropna().tolist()
        if str(value).strip() and str(value).strip().lower() != "nan"
    ]


def resolve_url(value: str, base_url: str) -> str:
    url = urljoin(base_url.rstrip("/") + "/", value)
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Unsupported or invalid URL: {value}")
    return url


async def scrape_page(
    page: Any, source_url: str, timeout_ms: int, settle_ms: int
) -> list[dict[str, Any]]:
    try:
        response = await page.goto(
            source_url,
            wait_until="domcontentloaded",
            timeout=timeout_ms,
        )
        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except PlaywrightTimeoutError:
            # Some public sites keep analytics or other requests active.
            pass

        try:
            await page.evaluate(DOM_SETTLE_SCRIPT, settle_ms)
        except Exception:
            # Continue with the DOM available if a page blocks script execution.
            pass

        # Extract only anchor elements. Keep unlabeled anchors for auditing too.
        anchors = await page.locator("a").evaluate_all(
            """elements => elements.map(a => ({
                link_text: (a.innerText || a.textContent || "").trim().replace(/\\s+/g, " "),
                aria_label: a.getAttribute("aria-label"),
                href: a.getAttribute("href"),
                title: a.getAttribute("title"),
                target: a.getAttribute("target"),
                rel: a.getAttribute("rel")
            }))"""
        )

        final_url = page.url
        page_title = await page.title()
        status = response.status if response else None
        return [
            {
                "source_url": source_url,
                "final_url": final_url,
                "page_title": page_title,
                **anchor,
                "has_aria_label": anchor["aria_label"] is not None and bool(anchor["aria_label"].strip()),
                "absolute_href": urljoin(final_url, anchor["href"]) if anchor["href"] else None,
                "page_status": status,
                "error": None,
            }
            for anchor in anchors
        ] or [{
            "source_url": source_url,
            "final_url": final_url,
            "page_title": page_title,
            "link_text": None,
            "aria_label": None,
            "has_aria_label": False,
            "href": None,
            "absolute_href": None,
            "title": None,
            "target": None,
            "rel": None,
            "page_status": status,
            "error": "No anchor elements found.",
        }]
    except Exception as exc:
        return [{
            "source_url": source_url,
            "final_url": None,
            "page_title": None,
            "link_text": None,
            "aria_label": None,
            "has_aria_label": False,
            "href": None,
            "absolute_href": None,
            "title": None,
            "target": None,
            "rel": None,
            "page_status": None,
            "error": f"{type(exc).__name__}: {exc}",
        }]


async def run(args: argparse.Namespace) -> None:
    urls = load_urls(args.input, args.url_column)
    if not urls:
        raise ValueError("No URLs were found in the selected Excel column.")

    base_url = args.base_url
    output_rows: list[dict[str, Any]] = []

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="PublicAnchorAccessibilityAudit/1.0 (respectful, user-initiated audit)"
        )
        page = await context.new_page()
        page.set_default_timeout(args.timeout)

        for index, raw_url in enumerate(urls, start=1):
            try:
                absolute_url = resolve_url(raw_url, base_url)
                print(f"[{index}/{len(urls)}] Scraping {absolute_url}")
                rows = await scrape_page(page, absolute_url, args.timeout, args.settle_ms)
                output_rows.extend(rows)
                print(f"  Found {len(rows)} anchor record(s).")
            except Exception as exc:
                output_rows.append({
                    "source_url": raw_url,
                    "final_url": None,
                    "page_title": None,
                    "link_text": None,
                    "aria_label": None,
                    "has_aria_label": False,
                    "href": None,
                    "absolute_href": None,
                    "title": None,
                    "target": None,
                    "rel": None,
                    "page_status": None,
                    "error": f"{type(exc).__name__}: {exc}",
                })
            if index < len(urls) and args.delay > 0:
                await asyncio.sleep(args.delay)

        await context.close()
        await browser.close()

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(output_rows).to_excel(output_path, index=False)
    print(f"\nFinished. Wrote {len(output_rows)} row(s) to: {output_path.resolve()}")


if __name__ == "__main__":
    parsed = parse_args()
    asyncio.run(run(parsed))
