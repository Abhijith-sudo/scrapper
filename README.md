# Public Website Anchor Accessibility Scraper

A Python tool for inspecting anchor-link accessibility attributes on public websites.

## What it does

- Reads page URLs from an Excel workbook.
- Supports relative paths (for example, `/Programs/CFH/DMCAH/NUPA/Pages/default.aspx`) and absolute URLs.
- Uses Playwright/Chromium so JavaScript-rendered pages can load.
- Waits for the DOM to become quiet before extraction.
- Inspects only HTML `<a>` elements.
- Exports one row per anchor to Excel, including its `aria-label`, visible text, `href`, `title`, and whether an ARIA label is present.
- Records page-level errors without stopping the entire batch.

## Requirements

- Python 3.10+
- A public website that can be accessed without authentication.
- Respect the website's terms, robots.txt guidance, and rate limits.

## Setup

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
playwright install chromium
```

## Prepare the input workbook

Create `input/sites.xlsx` with a column named `Relative URL`:

| Relative URL |
| --- |
| /Programs/CFH/DMCAH/NUPA/Pages/default.aspx |
| /Programs/CEH/DRSEM/Pages/RHB.aspx |

## Run

For CDPH:

```bash
python scraper.py --input input/sites.xlsx --base-url https://cdph.ca.gov/ --output output/anchor_results.xlsx
```

If your Excel column has a different name, pass it explicitly:

```bash
python scraper.py --input input/sites.xlsx --url-column "Page URL" --base-url https://cdph.ca.gov/ --output output/anchor_results.xlsx
```

Absolute URLs in the spreadsheet are used as-is. Relative URLs are resolved against the base URL.

## Output columns

`source_url`, `final_url`, `page_title`, `link_text`, `aria_label`, `has_aria_label`, `href`, `absolute_href`, `title`, `target`, `rel`, `page_status`, `error`.

The tool includes anchors without an `aria-label` so missing labels can also be audited. An empty label is not automatically proof of an accessibility failure; link purpose and accessible name computation may depend on other content.

## Notes

- The initial version processes pages sequentially and applies a delay between pages to avoid putting unnecessary load on public servers.
- DOM settling uses a bounded MutationObserver quiet-period wait; it does not wait forever for pages with continuously changing content.
- This is an audit/extraction tool, not a crawler: it visits only the URLs supplied in the workbook and does not follow discovered links.
