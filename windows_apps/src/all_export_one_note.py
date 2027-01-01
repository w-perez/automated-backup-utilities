import mimetypes
import os
import re
import requests
import time
from bs4 import BeautifulSoup
from dotenv import load_dotenv

# https://developer.microsoft.com/en-us/graph/graph-explorer
# Go to OneNote -> my notebooks
# Endpont should look like this
# https://graph.microsoft.com/v1.0/me/onenote/notebooks
# Copy access token to .env file

load_dotenv()
TOKEN = os.getenv("TOKEN") 
OUT_DIR = "onenote_export"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}

GRAPH_HOST = "https://" + "graph" + "." + "microsoft" + "." + "com"
BASE_URL = GRAPH_HOST + "/v1.0/me/onenote"


def safe_name(name):
    return re.sub(r'[\\/*?:"<>|]', "_", name).strip() or "Untitled"


def safe_get(url):
    while True:
        resp = requests.get(url, headers=HEADERS)
        if resp.status_code == 429:
            wait = int(resp.headers.get("Retry-After", 10))
            print(f"  [!] Rate limited (429). Pausing for {wait} seconds...")
            time.sleep(wait)
            continue
        # Brief delay between requests to avoid triggering burst limits
        time.sleep(0.25)
        return resp


def get_all_items(url):
    items = []
    while url:
        resp = safe_get(url)
        if resp.status_code != 200:
            print(f"  [!] API Error ({resp.status_code}) on {url}: {resp.text}")
            break
        data = resp.json()
        items.extend(data.get("value", []))
        url = data.get("@odata.nextLink")
    return items


def download_resource(url, folder, base_filename, fallback_ext=""):
    resp = safe_get(url)
    if resp.status_code != 200:
        print(f"  [!] Failed to download resource ({resp.status_code}): {url}")
        return None

    ext = os.path.splitext(base_filename)[1]
    if not ext:
        content_type = resp.headers.get("Content-Type", "").split(";")[0].strip()
        ext = mimetypes.guess_extension(content_type) or fallback_ext

    stem = os.path.splitext(base_filename)[0]
    filename = f"{safe_name(stem)}{ext}"
    filepath = os.path.join(folder, filename)

    counter = 1
    while os.path.exists(filepath):
        filename = f"{safe_name(stem)}_{counter}{ext}"
        filepath = os.path.join(folder, filename)
        counter += 1

    with open(filepath, "wb") as f:
        f.write(resp.content)
    return filename


def process_section(sec, current_dir, nb_name):
    sec_name = safe_name(sec["displayName"])
    sec_dir = os.path.join(current_dir, sec_name)
    assets_dir = os.path.join(sec_dir, "assets")
    os.makedirs(assets_dir, exist_ok=True)

    pages = get_all_items(sec["pagesUrl"])

    for page in pages:
        title = safe_name(page.get("title") or "Untitled")
        print(f"Exporting: {nb_name} > {sec_name} > {title}")

        content_resp = safe_get(page["contentUrl"])
        if content_resp.status_code != 200:
            print(f"  [!] Failed to fetch page content ({content_resp.status_code}): {title}")
            continue

        soup = BeautifulSoup(content_resp.text, "html.parser")

        # Download embedded images and rewrite src to local assets/
        for idx, img in enumerate(soup.find_all("img"), start=1):
            src = img.get("data-fullres-src") or img.get("src")
            if src and GRAPH_HOST in src:
                local_file = download_resource(
                    src, assets_dir, f"{title}_img_{idx}", ".png"
                )
                if local_file:
                    img["src"] = f"assets/{local_file}"
                    if img.has_attr("data-fullres-src"):
                        del img["data-fullres-src"]

        # Download file attachments (<object>) and replace with local link
        for idx, obj in enumerate(soup.find_all("object"), start=1):
            data_url = obj.get("data")
            att_name = obj.get("data-attachment") or f"{title}_attachment_{idx}"
            if data_url and GRAPH_HOST in data_url:
                local_file = download_resource(data_url, assets_dir, att_name)
                if local_file:
                    link = soup.new_tag("a", href=f"assets/{local_file}")
                    link.string = f"Attachment: {local_file}"
                    obj.replace_with(link)

        # Save updated HTML file (prevent overwriting pages with identical titles)
        html_path = os.path.join(sec_dir, f"{title}.html")
        counter = 1
        while os.path.exists(html_path):
            html_path = os.path.join(sec_dir, f"{title}_{counter}.html")
            counter += 1

        with open(html_path, "w", encoding="utf-8") as f:
            f.write(str(soup))


def process_section_group(sg, parent_dir, nb_name):
    sg_name = safe_name(sg["displayName"])
    sg_dir = os.path.join(parent_dir, sg_name)
    os.makedirs(sg_dir, exist_ok=True)

    # Export sections directly inside this group
    for sec in get_all_items(sg["sectionsUrl"]):
        process_section(sec, sg_dir, f"{nb_name} > {sg_name}")

    # Recursively export any nested sub-groups
    for sub_sg in get_all_items(sg["sectionGroupsUrl"]):
        process_section_group(sub_sg, sg_dir, f"{nb_name} > {sg_name}")


def export_all():
    nb_resp = safe_get(f"{BASE_URL}/notebooks")
    if nb_resp.status_code != 200:
        print(f"Error fetching notebooks: {nb_resp.status_code} - {nb_resp.text}")
        return

    notebooks = get_all_items(f"{BASE_URL}/notebooks")
    print(f"Found {len(notebooks)} notebook(s).")

    for nb in notebooks:
        nb_name = safe_name(nb["displayName"])
        nb_dir = os.path.join(OUT_DIR, nb_name)
        os.makedirs(nb_dir, exist_ok=True)

        # Export top-level sections
        for sec in get_all_items(nb["sectionsUrl"]):
            process_section(sec, nb_dir, nb_name)

        # Export sections inside section groups (folders)
        for sg in get_all_items(nb["sectionGroupsUrl"]):
            process_section_group(sg, nb_dir, nb_name)

    print(f"\nDone! Export saved to {OUT_DIR}")


if __name__ == "__main__":
    export_all()
