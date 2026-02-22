import asyncio
import os
import subprocess
import random
from parser import parse_torrent_file # Using your existing module

class TorrentEngine:
    def __init__(self, download_folder=r"D:\TorrentDownloads"):
        self.download_folder = download_folder
        
    async def run_download(self, torrent_file, download_type="Movie"):
        """The main loop that tt_gui will call"""
        os.makedirs(self.download_folder, exist_ok=True)
        
        # 1. Parsing metadata
        meta = parse_torrent_file(torrent_file)
        movie_name = meta.get('name', 'Download_Item')
        output_path = os.path.join(self.download_folder, movie_name)

        # 2. Run your existing download logic here...
        # (Insert your peer-finding and download_from_peers_async calls)
        
        # 3. Apply your FFmpeg Fix for Movies (The 94% Logic)
        if download_type == "Movie" and output_path.endswith(".mp4"):
            self.finalize_movie_file(output_path)

    def finalize_movie_file(self, input_path):
        """Your FFmpeg insurance policy"""
        output_path = input_path.replace(".mp4", "_Fixed.mp4")
        cmd = ['ffmpeg', '-y', '-i', input_path, '-c', 'copy', '-map', '0', output_path]
        try:
            subprocess.run(cmd, check=True, capture_output=True)
            print(f"✅ Success! Fixed movie saved to: {output_path}")
        except Exception as e:
            print(f"❌ FFmpeg failed: {e}")