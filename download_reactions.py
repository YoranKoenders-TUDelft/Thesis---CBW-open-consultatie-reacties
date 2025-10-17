# Download all reaction PDFs for a consultation from internetconsultatie.nl.

# Usage:
#     python download_reactions.py \
#         --url https://www.internetconsultatie.nl/cyberbeveiligingswet/reacties \
#         --out cbw_reacties

# Notes:
# - Some reactions have no downloadable file; those are skipped with a message.
# - The script follows pagination automatically.
# - Existing PDFs in the output folder are not re-downloaded (by filename).
# - The script uses a small delay between requests to respect site traffic.

import argparse
import os
import re
import time
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

DEFAULT_URL = "https://www.internetconsultatie.nl/cyberbeveiligingswet/reacties"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ReactionFetcher/1.0; +https://example.local)",
}

PDF_PATTERNS = [
    re.compile(r"\.pdf($|\?)", re.IGNORECASE),
    re.compile(r"/bestand($|/|\?)", re.IGNORECASE),  # common pattern on the site
]

NEXT_LINK_TEXT = re.compile(r"^\s*(volgende|next)\s*$", re.IGNORECASE)


def ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)


def get_soup(url: str, session: requests.Session) -> BeautifulSoup:
    r = session.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def find_all_reaction_links(list_page_soup: BeautifulSoup, base_url: str):

    # On a /reacties list page, collect links to individual reactions.
    # Reaction links typically contain '/reactie/' or look like '/<slug>/reactie/<id>'.

    links = set()
    for a in list_page_soup.select("a[href]"):
        href = a.get("href", "")
        if "/reactie/" in href:  # broad but effective
            links.add(urljoin(base_url, href))
    return sorted(links)


def find_next_page(list_page_soup: BeautifulSoup, base_url: str):

    # Try multiple strategies to find the 'next' page:
    # - <a rel="next">
    # - link text 'Volgende' or 'Next'
    # - common pagination structures

    # rel=next
    a = list_page_soup.select_one('a[rel="next"]')
    if a and a.get("href"):
        return urljoin(base_url, a["href"])

    # text-based
    for a in list_page_soup.select("a[href]"):
        if a.text and NEXT_LINK_TEXT.search(a.text):
            return urljoin(base_url, a["href"])

    # common pagination classes
    for sel in (".pagination a.next", "a.next", "li.next a"):
        a = list_page_soup.select_one(f"{sel}[href]")
        if a:
            return urljoin(base_url, a["href"])

    return None


def sanitize_filename(name: str) -> str:
    # Remove characters that are problematic on common filesystems
    return re.sub(r'[\\/*?:"<>|]+', "_", name).strip()


def extract_reaction_id_from_url(url: str) -> str:
    # Try to pull a numeric id or last path component to help uniqueness
    path = urlparse(url).path.rstrip("/")
    tail = path.split("/")[-1]
    # If tail isn't numeric, return the last two components
    if not tail.isdigit():
        return "-".join(path.split("/")[-2:])
    return tail


def find_pdf_link(reaction_soup: BeautifulSoup, base_url: str):
    # Search for a download link on a reaction page.
    # Heuristics:
    #   - Any <a> with href ending in .pdf
    #   - Any <a> whose href contains '/bestand'
    candidates = []
    for a in reaction_soup.select("a[href]"):
        href = a.get("href", "").strip()
        if not href:
            continue
        if any(p.search(href) for p in PDF_PATTERNS):
            candidates.append(urljoin(base_url, href))

    # Return first candidate if any
    return candidates[0] if candidates else None


def download_pdf(url: str, out_dir: str, base_name: str, session: requests.Session) -> str:
    r = session.get(url, headers=HEADERS, timeout=60, stream=True)
    r.raise_for_status()

    # Guess extension from URL (default .pdf)
    parsed = urlparse(url)
    filename = os.path.basename(parsed.path) or base_name + ".pdf"
    if not filename.lower().endswith(".pdf"):
        filename = base_name + ".pdf"

    filename = sanitize_filename(filename)
    out_path = os.path.join(out_dir, filename)

    # Skip existing file
    if os.path.exists(out_path):
        return out_path

    with open(out_path, "wb") as f:
        for chunk in r.iter_content(chunk_size=1024 * 64):
            if chunk:
                f.write(chunk)
    return out_path


def crawl_and_download(start_url: str, out_dir: str, delay: float = 0.7):
    ensure_dir(out_dir)
    session = requests.Session()

    page_url = start_url
    visited_pages = set()
    all_reaction_links = []

    print(f"Collecting reaction links starting at: {start_url}")
    while page_url and page_url not in visited_pages:
        visited_pages.add(page_url)
        try:
            soup = get_soup(page_url, session)
        except Exception as e:
            print(f"Failed to fetch list page: {page_url} -> {e}")
            break

        links = find_all_reaction_links(soup, page_url)
        print(f"- Found {len(links)} reaction links on {page_url}")
        all_reaction_links.extend(links)

        next_url = find_next_page(soup, page_url)
        if next_url and next_url not in visited_pages:
            page_url = next_url
            time.sleep(delay)
        else:
            page_url = None

    # De-duplicate while preserving order
    seen = set()
    unique_reactions = []
    for l in all_reaction_links:
        if l not in seen:
            unique_reactions.append(l)
            seen.add(l)

    print(f"Total unique reactions discovered: {len(unique_reactions)}")
    downloaded = 0
    skipped_no_pdf = 0
    skipped_existing = 0
    errors = 0

    for idx, react_url in enumerate(unique_reactions, start=1):
        rid = extract_reaction_id_from_url(react_url)
        base_name = f"{idx:04d}_reaction_{rid}"
        try:
            soup = get_soup(react_url, session)
            pdf_url = find_pdf_link(soup, react_url)
            if not pdf_url:
                print(f"[{idx:04d}] No PDF found -> {react_url}")
                skipped_no_pdf += 1
                time.sleep(delay)
                continue

            # Determine target filename for existence check
            parsed = urlparse(pdf_url)
            guessed = os.path.basename(parsed.path) or base_name + ".pdf"
            if not guessed.lower().endswith(".pdf"):
                guessed = base_name + ".pdf"
            guessed = sanitize_filename(guessed)
            out_path = os.path.join(out_dir, guessed)

            if os.path.exists(out_path):
                print(f"[{idx:04d}] Already exists, skipping: {out_path}")
                skipped_existing += 1
                time.sleep(delay)
                continue

            saved = download_pdf(pdf_url, out_dir, base_name, session)
            print(f"[{idx:04d}] Downloaded: {saved}")
            downloaded += 1
            time.sleep(delay)
        except requests.HTTPError as e:
            print(f"[{idx:04d}] HTTP error for {react_url}: {e}")
            errors += 1
        except Exception as e:
            print(f"[{idx:04d}] Error for {react_url}: {e}")
            errors += 1

    print("\nSummary")
    print("-------")
    print(f"Downloaded:       {downloaded}")
    print(f"Skipped (no PDF): {skipped_no_pdf}")
    print(f"Skipped (exists): {skipped_existing}")
    print(f"Errors:           {errors}")


def main():
    parser = argparse.ArgumentParser(description="Download reaction PDFs from internetconsultatie.nl")
    parser.add_argument("--url", default=DEFAULT_URL, help="Start URL of the consultation reactions page")
    parser.add_argument("--out", default="reaction_pdfs", help="Output folder")
    parser.add_argument("--delay", type=float, default=0.7, help="Delay (seconds) between requests")
    args = parser.parse_args()

    crawl_and_download(args.url, args.out, delay=args.delay)


if __name__ == "__main__":
    main()
