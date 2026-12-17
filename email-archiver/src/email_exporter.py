import argparse
import email
import html
import imaplib
import logging
import os
import re
import sqlite3
import time
from xhtml2pdf import pisa
from dotenv import load_dotenv
from email.header import decode_header
from pathlib import Path

# Set up basic logging
logging.basicConfig(
    level=logging.ERROR,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

load_dotenv()
IMAP_SERVER = os.getenv("IMAP_SERVER")  # Use "://office365.com" for Outlook
EMAIL_USER = os.getenv("EMAIL_USER")
ACCOUNT = EMAIL_USER.split('@')[0]
EMAIL_PASS = os.getenv("EMAIL_PASS")  # Your 16-character App Password
DB_FILE = "my_emails.db"
SAVE_DIR = "./attachments"

def init_database():
    """Creates the SQLite database and emails table if they don't exist."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS emails (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id TEXT UNIQUE,
            account TEXT,
            folder TEXT,
            sender TEXT,
            subject TEXT,
            date TEXT,
            body TEXT,
            attachment BOOLEAN
        )
    """)
    conn.commit()
    return conn

def test_imap_connection():
    try:
        logging.info("Attempting direct connection to IMAP...")
        # Explicitly providing the host and port bypassing environment managers
        mail = imaplib.IMAP4_SSL(IMAP_SERVER, 993)
        logging.info("Connection successful! Server responded.")
        mail.logout()
    except Exception as e:
        logging.error(f"Connection failed with error: {e}")

def connect_imap():
    logging.info(f"Connecting to {IMAP_SERVER}...")
    my_mail = imaplib.IMAP4_SSL(IMAP_SERVER)
    my_mail.login(EMAIL_USER, EMAIL_PASS)
    return my_mail

def get_email_folders():  
    mail = connect_imap()
    folders = []
    logging.info("Folders for this account on this server:")
    status, all_folders = mail.list()
    if status == 'OK':
        for folder in all_folders:
            # Decode if the folder is in bytes
            if isinstance(folder, bytes):
                folder_str = folder.decode('utf-8')
            else:
                folder_str = folder

            # Standard IMAP SPECIAL-USE flags (RFC 6154) and non-selectable flags
            SKIP_FLAGS = {
                r"\Noselect",   # Container folders (like "[Gmail]" or "[Yahoo]") that hold no emails
                r"\Trash",      # Deleted items / Bin
                r"\Junk",       # Spam / Bulk Mail
                r"\Drafts",     # Unsent drafts (optional, depending on your export goal)
            }
        
            if not args.include_archive:
                SKIP_FLAGS.update({r"\All", r"\Archive"})

            # IMAP LIST format: '(\\HasNoChildren \\Trash) "/" "[Yahoo]/Trash"'
            match = re.match(r'\((?P<flags>.*?)\)\s+"(?P<delim>.*?)"\s+(?P<name>.*)', folder_str)
            if not match:
                continue

            flags = set(match.group("flags").split())
            folder_name = match.group("name").strip('"')

            # Check standardized IMAP flags (works across Gmail, Yahoo, Outlook, etc.)
            if flags & SKIP_FLAGS:
                logging.info(f"Skipping systemic folder ({flags & SKIP_FLAGS}): {folder_name}")
                continue    

            # Fallback keyword check for older/non-compliant IMAP servers
            skip_keywords = ["trash", "spam", "junk", "bulk", "deleted"]
            if not args.include_archive:
                skip_keywords.extend(["all mail", "archive"])

            if any(keyword in folder_name.lower() for keyword in skip_keywords):
                logging.info(f"Skipping systemic folder (keyword match): {folder_name}")
                continue
            
            folders.append(folder_name)
    else:
        logging.error("Failed to retrieve folder list.")
    return folders

def decode_mime_header(header_value):
    """Decodes email headers like Subject and From into human-readable text."""
    if not header_value:
        return ""
    decoded_fragments = decode_header(header_value)
    header_text = ""
    for fragment, encoding in decoded_fragments:
        try: 
            if isinstance(fragment, bytes):
                header_text += fragment.decode(encoding or "utf-8", errors="ignore")
            else:
                header_text += str(fragment)
        except LookupError as e:
            logging.error(f"Fragment:{fragment}\n")
    return header_text

def get_email_body(msg):
    """Extracts the plain text body from an email message."""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            content_disposition = str(part.get("Content-Disposition"))
            if content_type == "text/plain" and "attachment" not in content_disposition:
                return part.get_payload(decode=True).decode(errors="ignore")
    else:
        return msg.get_payload(decode=True).decode(errors="ignore")
    return ""

def get_body(msg):
    """Extract HTML or plain text from an email.message.Message object."""
    html_body, text_body = "", ""

    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            disposition = str(part.get("Content-Disposition", ""))
            if "attachment" in disposition:
                continue

            payload = part.get_payload(decode=True)
            if not payload:
                continue

            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")

            if content_type == "text/html":
                html_body = decoded
            elif content_type == "text/plain" and not text_body:
                text_body = decoded
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if msg.get_content_type() == "text/html":
                html_body = decoded
            else:
                text_body = decoded

    if html_body:
        return html_body
    escaped = html.escape(text_body)
    return f"<pre style='white-space: pre-wrap; font-family: sans-serif;'>{escaped}</pre>"

def has_attachment(bodystructure):
    """Look for "ATTACHMENT" or "FILENAME" in the IMAP structure response"""
    if (
        '"ATTACHMENT"' in bodystructure.upper()
        or '"FILENAME"' in bodystructure.upper()
    ):
        return True
    else:
        return False

def download_attachment(msg):
    for part in msg.walk():
        # Skip multipart containers
        if part.get_content_maintype() == "multipart":
            continue

        # Check if the part is an attachment
        content_disposition = str(part.get("Content-Disposition"))
        if "attachment" in content_disposition:
            filename = part.get_filename()

            if filename:
                # Decode the filename in case it contains special characters/encoding
                decoded_name, encoding = decode_header(filename)[0]
                if isinstance(decoded_name, bytes):
                    filename = decoded_name.decode(encoding or "utf-8")

                # Sanitize filename to prevent path traversal issues
                filename = os.path.basename(filename)
                filepath = os.path.join(SAVE_DIR, filename)

                # This is avoid overwritting files with the same name
                num = 2
                save_file = filepath
                while(Path(save_file).is_file()):
                    name = Path(save_file).stem
                    ext = Path(save_file).suffix   
                    save_file = os.path.join(SAVE_DIR, f"{name}_{str(num)}{ext}")
                    num += 1

                # Write the binary payload to disk    
                with open(save_file, "wb") as f:
                    f.write(part.get_payload(decode=True))
                print(f"Downloaded: {save_file}")

def fetch_and_save_emails(folders=[]):
    conn = init_database()
    cursor = conn.cursor()
    mail = connect_imap()
    
    if folders == []:
        folder = get_email_folders()

    for folder_name in folders:
        logging.info(f"\n--- Processing Folder: {folder_name} ---")

        # Select the current folder (use readonly=True to protect your emails)
        mail.select(f'"{folder_name}"', readonly=True)
        
        # Search for all emails in this specific folder
        status, messages = mail.search(None, "ALL")
        email_ids = messages[0].split()

        num_emails = len(email_ids)
        logging.info(f"Found {num_emails} emails in '{folder_name}' to process.")

        # Keep track of how many emails we have exported in the current folder
        export_count = 0

        #email_ids[:] = email_ids[:5] #uncomment to only process a couple of emails in a folder
        for e_id in email_ids:
            print(f"\rFetching email id:{str(e_id, encoding="utf-8")}/{num_emails}", end="", flush=True)

            # Determine if email has an attachment
            status, data = mail.fetch(e_id, "(BODYSTRUCTURE)")
            bodystructure = data[0].decode("utf-8", errors="ignore")
            attachment = has_attachment(bodystructure)

            # This is to reconnect when the connection becomes stale and/or gets dropped
            for attempt in range(3):
                try:
                    status, msg_data = mail.fetch(e_id, "(RFC822)")
                    break  # Success, exit retry loop
                except imaplib.IMAP4.abort:
                    if attempt == 2:
                        raise  # Re-raise if all retries fail
                    time.sleep(2)
                    # Re-establish the dropped connection
                    mail = connect_imap()

            for response_part in msg_data:
                if isinstance(response_part, tuple):
                    msg = email.message_from_bytes(response_part[1])
                    account = ACCOUNT
                    message_id = msg.get("Message-ID", f"fallback_{folder_name}_{e_id.decode()}")
                    
                    subject = decode_mime_header(msg.get("Subject"))
                    sender = decode_mime_header(msg.get("From"))
                    date = msg.get("Date")
                    body = get_email_body(msg)
                    
                    try:
                        cursor.execute("""
                            INSERT INTO emails (message_id, account, folder, sender, subject, date, body, attachment)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """, (message_id, account, folder_name, sender, subject, date, body, attachment))
                        export_count += 1
                    except sqlite3.IntegrityError:
                        # Skip duplicate across folders
                        pass

        conn.commit()
        logging.info(f"Successfully exported {export_count} new emails from '{folder_name}'.")

    # Clean up connections
    conn.close()
    mail.logout()

def export_emails(folder=[]):
    if folders == []:
        all_folders = folders
    else:
        all_folders = get_email_folders()
    # File storing already completed folders
    folders_file = f"{ACCOUNT}_folders.txt"
    if Path(folders_file).is_file():
        with open(folders_file, "r") as f:
            folders_from_file = f.readlines()
        raw_folders = set(folders_from_file)
        completed = {item.rstrip('\n') for item in raw_folders}
        folders = [x for x in all_folders if x not in completed]
    else:
        folders = all_folders

    for folder in folders:
        fetch_and_save_emails([folder])
        with open(folders_file, "a") as f:
            f.write(folder + '\n')

def export_emails_pdf(folders=[]):
    mail = connect_imap()
    
    if folders == []:
        folders = get_email_folders()

    for folder_name in folders:
        logging.info(f"\n--- Processing Folder: {folder_name} ---")

        # Select the current folder (use readonly=True to protect your emails)
        mail.select(f'"{folder_name}"', readonly=True)
        
        # Search for all emails in this specific folder
        status, messages = mail.search(None, "ALL")
        email_ids = messages[0].split()

        num_emails = len(email_ids)
        logging.info(f"Found {num_emails} emails in '{folder_name}' to process.")

        # Keep track of how many emails we have exported in the current folder
        export_count = 0

        #email_ids[:] = email_ids[:5] #uncomment to only process a couple of emails in a folder
        for e_id in email_ids:
            print(f"\rFetching email id:{str(e_id, encoding="utf-8")}/{num_emails}", end="", flush=True)

            # Determine if email has an attachment
            status, data = mail.fetch(e_id, "(BODYSTRUCTURE)")
            bodystructure = data[0].decode("utf-8", errors="ignore")
            attachment = has_attachment(bodystructure)

            # This is to reconnect when the connection becomes stale and/or gets dropped
            for attempt in range(3):
                try:
                    status, msg_data = mail.fetch(e_id, "(RFC822)")
                    break  # Success, exit retry loop
                except imaplib.IMAP4.abort:
                    if attempt == 2:
                        raise  # Re-raise if all retries fail
                    time.sleep(2)
                    # Re-establish the dropped connection
                    mail = connect_imap()
            idx = str(e_id).replace("\'", "")
            for response_part in msg_data:
                if isinstance(response_part, tuple):
                    msg = email.message_from_bytes(response_part[1])
                    account = ACCOUNT
                    message_id = msg.get("Message-ID", f"fallback_{folder_name}_{e_id.decode()}")
                    
                    subject = decode_mime_header(msg.get("Subject"))
                    sender = decode_mime_header(msg.get("From"))
                    date = msg.get("Date")
                    body = get_body(msg)

                    # TODO create new option in argparse to provide search terms
                    if "healey" in sender.lower() or "boldsign" in sender.lower():
                        export_count += 1
                        logging.info(f"Found email matching pattern. Subject:{subject}")
                        doc_html = f"""
                        <html>
                        <body style="font-family: sans-serif; line-height: 1.4;">
                            <div style="border-bottom: 1px solid #ccc; margin-bottom: 16px; padding-bottom: 8px;">
                            <div><strong>Subject:</strong> {html.escape(subject)}</div>
                            <div><strong>From:</strong> {html.escape(sender)}</div>
                            <div><strong>Date:</strong> {html.escape(date)}</div>
                            </div>
                            {body}
                        </body>
                        </html>
                        """
                        
                        safe_name = re.sub(r"[^\w\-_ ]", "_", subject)[:50].strip() or f"email_{idx}"
                        clean_body = re.sub(r"height\s*:\s*100%\s*;?", "", doc_html, flags=re.IGNORECASE)
                        with open(f"pdfs/{idx}_{safe_name}.pdf", "wb") as pdf_file:
                            pisa.CreatePDF(clean_body, dest=pdf_file)
                        if has_attachment:
                            download_attachment(msg)
                    else:
                        logging.error(f"Skipping email not matching pattern. e_id: {idx} Sender:{sender} Subject:{subject}")

        logging.info(f"Successfully exported {export_count} new emails from '{folder_name} into pdf format'.")

    # Clean up connections
    mail.logout()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Email Exporter")
    action_group = parser.add_mutually_exclusive_group(required=True)
    action_group.add_argument("-l", "--list", action="store_true", help="List the email folders of the account.")
    action_group.add_argument("-e", "--export", action="store_true", help="Export email into sqlite database.")
    action_group.add_argument("-t", "--test", action="store_true", help="Test email connection.")
    action_group.add_argument("-p", "--pdf", action="store_true", help="Export email messages to pdf files.")
    parser.add_argument("-a", "--include-archive", action="store_true", help="Include archive and 'All Mail' folders when listing or exporting.")
    parser.add_argument("-f", "--folder", help="Restrict export options to this single folder.")

    args = parser.parse_args()
    folder = []
    if args.folder:
        folder = [args.folder]
    if args.test:
        test_imap_connection()
    elif args.list:
        folder_list = get_email_folders()
        for folder in folder_list:
            logging.info(folder)
    elif args.export:
        export_emails(folder)
    elif args.pdf:
        export_emails_pdf(folder)