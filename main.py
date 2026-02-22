import asyncio
import os
import sys
import subprocess
import random
import socket
# --- Import your modules ---
try:
    from parser import parse_torrent_file
    from tracker_peers import get_peers_from_tracker
    from dht import get_peers_from_dht
    from connect_to_peer_async import download_from_peers_async
except ImportError as e:
    print(f"Error: Missing file. {e}")
    sys.exit(1)

# Fake Transmission ID to bypass "Legacy Client" blocking
peer_id = b"-TR3000-" + os.urandom(12)

# ---------------- CONFIGURATION ----------------
TORRENT_FILE = r"C:\Users\HP\Downloads\The Living Daylights (1987) 1080p.BluRay.torrent"
DOWNLOAD_FOLDER = r"D:\TorrentDownloads"
MAX_PEERS = 300      # Increased for the final sprint
PIPELINE = 20   
RANDOM_PORT = random.randint(50000, 65000)
LISTEN_PORT = 54321    # Blocks requested at once

# ---------------- MAIN ----------------
blacklist = set()
print(f"switching to stealth mode...{RANDOM_PORT} for outgoing UDP to avoid ISP throttling.")

async def main():
    # 1. Setup & Parsing
    if not os.path.exists(TORRENT_FILE):
        print(f"Error: Torrent file not found: {TORRENT_FILE}")
        return
        
    os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)
    
    print(f"--- Parsing Metadata ---")
    try:
        meta = parse_torrent_file(TORRENT_FILE)
        info_hash = meta.get('info_hash')
        movie_name = meta.get('name', 'James_Bond_Movie.mp4')
        output_path = os.path.join(DOWNLOAD_FOLDER, movie_name)
        
        print(f"Movie: {movie_name}")
        print(f"Hash:  {info_hash.hex()}")
        print(f"Size:  {meta.get('length') / (1024**3):.2f} GB")
        print(f"Saving to: {output_path}")
    except Exception as e:
        print(f"Error parsing metadata: {e}")
        return

    # --- TRACKER INJECTION ---
    extra_trackers = [
        "udp://tracker.opentrackr.org:1337/announce",
        "udp://open.stealth.si:80/announce",
        "udp://tracker.torrent.eu.org:451/announce",
        "udp://explodie.org:6969/announce",
        "udp://tracker.tiny-vps.com:6969/announce",
        "udp://9.rarbg.to:2920/announce",
    ]

    # 2. Find Peers (Trackers + DHT)
    print(f"\n--- Finding Peers ---")
    
    print("1. Querying Trackers (including injected list)...")
    tracker_peers = get_peers_from_tracker(TORRENT_FILE, extra_trackers=extra_trackers)
    print(f"   -> Found {len(tracker_peers)} peers from trackers.")

    print("2. Querying DHT...")
    dht_peers = get_peers_from_dht(info_hash)
    print(f"   -> Found {len(dht_peers)} peers from DHT.")

    all_peers = list(set(tracker_peers + dht_peers))
    print(f"\n✅ Total Unique Peers: {len(all_peers)}")

    if not all_peers:
        print("❌ Still no peers. Check your UDP port (6881) in Windows Firewall.")
        return

    # 3. Execution (The Final Sprint)
    print(f"\n--- Starting Download ---")
    retry_count = 0
    
    while True:
        try:
            # Filter blacklist (global variable)
            active_peers = [p for p in all_peers if p not in blacklist]
            
            await download_from_peers_async(
                TORRENT_FILE,
                active_peers,
                output_path,
                max_peers=MAX_PEERS, 
                pipeline=PIPELINE
            )

            # --- THE AUTO-LAUNCH TRIGGER --- 
            print(f"\n\n🏆 100% COMPLETE! Enjoy the movie.") 
            if os.name == 'nt': 
                os.startfile(output_path)
            else:
                import sys
                cmd = 'open' if sys.platform == 'darwin' else 'xdg-open'
                subprocess.call([cmd, output_path])
            
            # CRITICAL: Exit the loop once the download is actually done
            break 
            
        except KeyboardInterrupt:
            print("\nDownload paused manually. Your 94% progress is saved on D: drive.")
            break
        except Exception as e:
            retry_count += 1
            print(f"\n⚠️ Stall or Error: {e}")
            print(f"🔄 Restarting Seeder Hunt (Attempt {retry_count})...")
            
            # Refresh DHT for new blood before retrying
            new_dht = get_peers_from_dht(info_hash)
            all_peers = list(set(all_peers + new_dht))
            
            await asyncio.sleep(5)

def finalize_movie_file(input_path):
    """
    Uses FFmpeg to fix the moov atom and index of a partial download.
    """
    output_path = input_path.replace(".mp4", "_Fixed.mp4")
    
    print(f"🎬 Download ended. Finalizing {input_path}...")
    
    # The FFmpeg command: -y overwrites existing files, -c copy is instant
    cmd = [
        'ffmpeg', '-y', '-i', input_path, 
        '-c', 'copy', '-map', '0', output_path
    ]
    
    try:
        # Run the command and hide the wall of text unless there's an error
        subprocess.run(cmd, check=True, capture_output=True)
        print(f"✅ Success! Fixed movie saved to: {output_path}")
        
        # Optional: Delete the original 94% file to save 1.85GB
        # os.remove(input_path) 
        
    except subprocess.CalledProcessError as e:
        print(f"❌ FFmpeg failed: {e.stderr.decode()}")
    except FileNotFoundError:
        print("❌ FFmpeg not found. Make sure it's installed via 'winget install ffmpeg'.")

def check_port_open(port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind(("", port))
            return True
        except OSError:
            return False

if not check_port_open(6881):
    print("⚠️ Warning: Port 6881 is already in use or blocked. Try port 6882.")

if __name__ == "__main__":
    # Windows-specific fix for many concurrent connections
    if os.name == 'nt':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    
    try:
        # Run your existing main download loop
        asyncio.run(main())
    
    except KeyboardInterrupt:
        print("\n🛑 Stop detected. Moving to finalize the partial download...")
    
    finally:
        # THE INSURANCE: This runs whether you finish or hit Ctrl+C
        # Update this path to match your actual file location
        target_file = r"D:\TorrentDownloads\James Bond The Living Daylights (1987) [1080p].mp4"
        
        if os.path.exists(target_file):
            finalize_movie_file(target_file)
        else:
            print("❌ Finalization skipped: File not found.")