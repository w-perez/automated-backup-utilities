import ast
import csv
import json
import openpyxl
import os
import sqlite3
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# Date string used for file name (csv export)
date_str = datetime.now().strftime("%Y%m%d")

# Read-only scope is sufficient for pulling playlist and item details
SCOPES = ['https://www.googleapis.com/auth/youtube.readonly']
THUMBS_DIR = "./thumbnails"

def init_database(db_file):
    """Creates the SQLite database and videos table if it does not exist."""
    conn = sqlite3.connect(db_file)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            playlist_name TEXT,
            playlist_id TEXT,
            playlist_position INTEGER,
            title TEXT,
            channel_title TEXT,
            channel_id TEXT,
            video_id TEXT,
            video_link TEXT,
            published_at TEXT,
            duration TEXT,
            view_count INTEGER,
            like_count INTEGER,
            comment_count INTEGER,
            description TEXT,
            tags TEXT,
            thumbnail BLOB
        )
    """)
    conn.commit()
    return conn

def get_youtube_service():
    creds = None
    # Look for existing token file to bypass login screen if already authenticated
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
    
    # Authenticate via browser if credentials do not exist or are invalid
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                'client_secret.json', SCOPES)
            creds = flow.run_local_server(port=0)
        with open('token.json', 'w') as token:
            token.write(creds.to_json())

    return build('youtube', 'v3', credentials=creds)

def get_existing_video_ids(db_file="my_youtube_db.db"):
    conn = init_database(db_file)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT video_id from videos
    """)
    video_ids = [row[0] for row in cursor.fetchall()]
    conn.close()
    return video_ids

def get_existing_playlist_videos(playlist_name, db_file="my_youtube_db.db"):
    conn = init_database(db_file)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("""
        select * from videos
        where playlist_name = '{}'
    """.format(playlist_name))
    videos = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return videos
    
def export_playlists_to_csv(youtube, output_file=f"youtube_playlists_export_{date_str}.csv"):
    print(f"Starting export to {output_file}...")
    
    with open(output_file, mode="w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["Playlist Name", "Playlist ID", "Playlist Position", "Video Name", "Video Link", "Video ID", "Channel Title", "Channel ID", "Published At", "Description"])

        try:
            playlists_request = youtube.playlists().list(
                part="snippet,id",
                mine=True,
                maxResults=50
            )
            
            playlist_count = 0
            video_count = 0

            while playlists_request:
                playlists_response = playlists_request.execute()
                now_str = datetime.now().strftime("%Y%m%d_%H_%M_%S")
                file_path = os.path.join("api_json", f"playlist_response_{now_str}.json")
                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(playlists_response, f, indent=4, ensure_ascii=False)
                for playlist in playlists_response.get("items", []):
                    playlist_id = playlist["id"]
                    playlist_name = playlist["snippet"]["title"]
                    playlist_count += 1
                    print(f"Processing playlist: {playlist_name}")
                    
                    items_request = youtube.playlistItems().list(
                        part="snippet",
                        playlistId=playlist_id,
                        maxResults=50
                    )
                    
                    while items_request:
                        items_response = items_request.execute()
                        
                        for item in items_response.get("items", []):
                            snippet = item.get("snippet", {})
                            playlist_position = item["snippet"]["position"]
                            video_name = item["snippet"]["title"]
                            video_id = item["snippet"]["resourceId"]["videoId"]
                            channel_title = snippet.get("channelTitle"),
                            channel_id = snippet.get("channelId"),
                            published_at = snippet.get("publishedAt")
                            description = snippet.get("description")
                            
                            video_link = f"https://youtube.com/watch?v={video_id}"
                            writer.writerow([playlist_name, playlist_id, playlist_position, video_name, video_link, video_id, channel_title, channel_id, published_at, description])
                            video_count += 1
                        
                        # Fetch the next batch of videos inside this specific playlist
                        items_request = youtube.playlistItems().list_next(items_request, items_response)
                
                # Fetch the next batch of playlists owned by the account
                playlists_request = youtube.playlists().list_next(playlists_request, playlists_response)
                
            print(f"\nSuccess! Exported {playlist_count} playlists and {video_count} videos to {output_file}")
            
        except Exception as e:
            print(f"An error occurred during API execution: {e}")

def export_mix_playlists_to_csv(youtube, playlists, output_file=f"youtube_playlists_export_{date_str}.csv"):
    print(f"Starting export to {output_file}...")
            
    with open(output_file, mode="w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["Playlist Name", "Playlist ID", "Playlist Position", "Video Name", "Video Link", "Video ID", "Channel Title", "Channel ID", "Published At", "Description"])
   
        for playlist in playlists:
            MIX_PLAYLIST_ID = playlist["list_id"]
            VIDEO_ID = MIX_PLAYLIST_ID.removeprefix("RD")
            playlist_name = playlist["title"]
            playlist_count = 0
            video_count = 0

            try:
                items_request = youtube.playlistItems().list(
                    part="snippet",
                    playlistId=MIX_PLAYLIST_ID,
                    maxResults=50
                )

                while items_request:
                    items_response = items_request.execute()

                    for item in items_response.get("items", []):
                        snippet = item.get("snippet", {})
                        playlist_position = item["snippet"]["position"]
                        video_name = item["snippet"]["title"]
                        video_id = item["snippet"]["resourceId"]["videoId"]
                        channel_title = snippet.get("channelTitle"),
                        channel_id = snippet.get("channelId"),
                        published_at = snippet.get("publishedAt")
                        description = snippet.get("description")
                        
                        video_link = f"https://youtube.com/watch?v={video_id}"
                        writer.writerow([playlist_name, MIX_PLAYLIST_ID, playlist_position, video_name, video_link, video_id, channel_title, channel_id, published_at, description])
                        video_count += 1
                    
                    # Fetch the next batch of videos inside this specific playlist
                    items_request = youtube.playlistItems().list_next(items_request, items_response)
                        
                print(f"\nSuccess! Exported {playlist_count} playlists and {video_count} videos to {output_file}")
                    
            except Exception as e:
                print(f"An error occurred during API execution: {e}")

def export_playlists_to_db(youtube, playlists, db_file="my_youtube_db.db"):
    video_ids = get_existing_video_ids(db_file)
    conn = init_database(db_file)
    cursor = conn.cursor()
    
    print(f"Starting export to {db_file}...")

    playlist_count = 0
    video_count = 0

    for playlist in playlists:
        MIX_PLAYLIST_ID = playlist["list_id"]
        playlist_name = playlist["title"]
        playlist_count += 1
        video_count = 0
        print(f"Processing playlist: {playlist_name}")
        
        # Fetch all nested video items inside playlist
        items_request = youtube.playlistItems().list(
            part="snippet",
            playlistId=MIX_PLAYLIST_ID,
            maxResults=50
        )
        
        while items_request:
            items_response = items_request.execute()
            
            for item in items_response.get("items", []):
                video_id = item["snippet"]["resourceId"]["videoId"]
                if video_id in video_ids:
                    print("Video ID", video_id, "already exists in database.")
                    continue
                video_info = get_video_details(youtube, video_id)
                # If video does not exist, we go with details saved in playlist 
                # and fill in the rest with default null values
                if video_info is None:
                    video_info = get_deleted_video_details(item["snippet"], video_id)
                video_info["Playlist Name"] = playlist_name
                video_info["Playlist ID"] = MIX_PLAYLIST_ID
                video_info["Playlist Position"] = item["snippet"]["position"]
                video_link = f"https://youtube.com/watch?v={video_id}"
                video_info["Video Link"] = video_link

                try:
                    cursor.execute("""
                        INSERT INTO videos (playlist_name, playlist_id, playlist_position, title, channel_title, channel_id, video_id, video_link, published_at, duration, view_count, like_count, comment_count, description, tags, thumbnail)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (video_info["Playlist Name"], video_info["Playlist ID"], video_info["Playlist Position"], video_info["Title"], video_info["Channel Title"], video_info["Channel ID"], video_info["Video_id"], video_info["Video Link"], video_info["Published At"], video_info["Duration"], video_info["View Count"], video_info["Like Count"], video_info["Comment Count"], video_info["Description"], video_info["Tags"], video_info["Thumbnail"]))
                    video_count += 1
                except sqlite3.IntegrityError:
                    # Skip duplicate across folders
                    print("Skipping duplicate entry for:", video_id)
                    pass

            # Fetch the next batch of videos inside this specific playlist
            items_request = youtube.playlistItems().list_next(items_request, items_response)
    
    print(f"\nSuccess! Exported {playlist_count} playlists and {video_count} videos to {db_file}")

    conn.commit()
    conn.close()

def add_playlist_video(youtube, playlist_id, video_position, db_file="my_youtube_db.db"):
    conn = init_database(db_file)
    cursor = conn.cursor()

    request = youtube.playlistItems().list(
        part="snippet",
        playlistId=playlist_id,
        maxResults=50
    )
    while request:
        response = request.execute()

        for item in response.get("items", []):
            snippet = item.get("snippet", {})
            content_details = item.get("contentDetails", {})
            status = item.get("status", {})
            position = item["snippet"]["position"]
            if video_position != position:
                continue
            # Extract video ID from contentDetails or snippet.resourceId
            my_video_id = content_details.get("videoId") or snippet.get("resourceId", {}).get("videoId")
            video_info = get_video_details(youtube, my_video_id, print_details=True)
            # If video does not exist, we go with details saved in playlist 
            # and fill in the rest with default null values
            if video_info is None:
                print("Could not find video with id:", my_video_id)
                #return
            video_info["Playlist Name"] = playlist_id
            video_info["Playlist ID"] = playlist_id
            video_info["Playlist Position"] = item["snippet"]["position"]
            video_link = f"https://youtube.com/watch?v={my_video_id}"
            video_info["Video Link"] = video_link
            print(video_info)
            '''
            try:
                cursor.execute("""
                    INSERT INTO videos (playlist_name, playlist_id, playlist_position, title, channel_title, channel_id, video_id, video_link, published_at, duration, view_count, like_count, comment_count, description, tags, thumbnail)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (video_info["Playlist Name"], video_info["Playlist ID"], video_info["Playlist Position"], video_info["Title"], video_info["Channel Title"], video_info["Channel ID"], video_info["Video_id"], video_info["Video Link"], video_info["Published At"], video_info["Duration"], video_info["View Count"], video_info["Like Count"], video_info["Comment Count"], video_info["Description"], video_info["Tags"], video_info["Thumbnail"]))
                with open("all_ids.txt", "a") as f:
                    f.write(my_video_id + "\n")
            except sqlite3.IntegrityError:
                # Skip duplicate across folders
                pass
            '''
            
        request = youtube.playlistItems().list_next(request, response)

def get_video_details(youtube, video_id, print_details=False):
    print(f"\nFetching details for Video ID: {video_id}...")
    try:
        # Request metadata (snippet), stats (statistics), and duration (contentDetails)
        request = youtube.videos().list(
            part="snippet,statistics,contentDetails",
            id=video_id
        )
        response = request.execute()

        # Exit early if the video ID is invalid or cannot be found
        if not response.get("items"):
            print("No video found with that ID.")
            return None

        video_data = response["items"][0]
        snippet = video_data.get("snippet", {})
        stats = video_data.get("statistics", {})
        details = video_data.get("contentDetails", {})
        thumbnails = snippet.get("thumbnails")
        

        info = {
            "Title": snippet.get("title"),
            "Channel Title": snippet.get("channelTitle"),
            "Channel ID": snippet.get("channelId"),
            "Video_id": video_id,
            "Published At": snippet.get("publishedAt"),
            "Duration": details.get("duration"),  # Format: ISO 8601 (e.g., PT14M32S)
            "View Count": stats.get("viewCount"),
            "Like Count": stats.get("likeCount"),
            "Comment Count": stats.get("commentCount"),
            "Description": snippet.get("description"),
            "Tags": ','.join(snippet.get("tags", []))
        }

        # Print layout nicely formatted to console
        if print_details:
            print("-" * 50)
            for key, value in info.items():
                if key == "Tags":
                    #print(f"{key}: {', '.join(value) if value else 'None'}")
                    print(f"{key}: {value}")
                elif key == "Description":
                    # Truncate descriptions so they don't flood your terminal screen
                    short_desc = value.split('\n')[0][:80] + "..." if value else "None"
                    print(f"{key}: {short_desc}")
                else:
                    print(f"{key}: {value}")
            print("-" * 50)

        # Fall back to 'high' if 'standard' quality isn't available for that video
        thumb_info = thumbnails.get("standard") or thumbnails.get("high")
        if not thumb_info:
            raise ValueError("No suitable thumbnail found for this video.")

        filename = f"{video_id}_thumbnail.jpg"
        filepath = os.path.join(THUMBS_DIR, filename)
        if not (Path(filepath).is_file()):
            urllib.request.urlretrieve(thumb_info["url"], filepath)

        time.sleep(1)

        with open(filepath, "rb") as file:
            binary_data = file.read()

        info["Thumbnail"] = binary_data
        return info

    except Exception as e:
        print(f"An error occurred while fetching video details: {e}")
        return None

def get_deleted_video_details(snippet, video_id):
    video_info = {
        "Title": snippet.get("title"),
        "Channel Title": snippet.get("channelTitle"),
        "Channel ID": snippet.get("channelId"),
        "Video_id": video_id,
        "Published At": snippet.get("publishedAt"),
        "Duration": "",
        "View Count": 0,
        "Like Count": 0,
        "Comment Count": 0,
        "Description": snippet.get("description"),
        "Tags": ';'.join(snippet.get("tags", [])),
        "Thumbnail": None
    }
    return video_info

def export_video_json(video_id, video_data):
    data = ast.literal_eval(str(video_data))
    #data = json.loads(str(video_data))
    output_dir = Path("json")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_file = output_dir / f"{video_id}.json"
    with output_file.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)

def get_existing_playlist_videos_excel(playlist_name, excel_file="my_youtube_export.xlsx"):
    wb = openpyxl.load_workbook(excel_file, data_only=False)
    sheet = wb["youtube_playlists_export_202612"]

    # Extract headers from the first row
    rows = list(sheet.iter_rows(values_only=True))
    headers = rows[0]

    # Find the index of the column you want to filter by
    target_col_index = headers.index("Playlist Name")
    target_value = playlist_name

    # Build the list of dictionaries for matching rows
    result = [
        dict(zip(headers, row))
        for row in rows[1:]
        if row[target_col_index] == target_value
    ]

    return result

def compare_db_to_excel(playlist_name):
    db_videos = []
    videos = get_existing_playlist_videos(playlist_name)
    for video in videos:
        #print(video["playlist_position"], video["video_id"])
        db_videos.append(f'{video["playlist_position"]}_{video["video_id"]}')

    excel_videos = []
    videos = get_existing_playlist_videos_excel(playlist_name)
    for video in videos:
        #print(video["Playlist Position"], video["Video ID"])
        excel_videos.append(f'{video["Playlist Position"]}_{video["Video ID"]}')

    existing_ids = get_existing_video_ids()

    absent_videos = [x for x in excel_videos if x not in set(db_videos)]
    for video in absent_videos:
        (playlist_position, video_id) = video.split('_', 1)
        if video_id.startswith("=-"):
            video_id = video_id[1:]
        #print(playlist_position, video_id)
        if video_id not in existing_ids:
            print("NOT FOUND:", video)

def export_mix_playlists_to_db(youtube, playlist_json="mix_playlists.json"):

    with open(playlist_json, "r", encoding="utf-8") as file:
        playlists = json.load(file)

    export_playlists_to_db(youtube, playlists)

if __name__ == "__main__":
    youtube_service = get_youtube_service()
